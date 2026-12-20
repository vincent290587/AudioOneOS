/*
 * pcmhash: the S/PDIF monitor's bit-perfect hash of a FLAC or WAV file.
 *
 *   pcmhash [FILE]          (no FILE or "-": standard input)
 *
 * Decodes the file and computes what audio_fpga's spdif_mon adds up for it
 * on the wire: for each non-zero sample, placed MSB-first in the 24-bit
 * S/PDIF word (16-bit: s << 8), h = fmix32(s | channel << 24) is added to a
 * 64-bit sum. Prints one JSON line:
 *
 *   {"format":"flac","rate":44100,"bits":16,"channels":2,"frames":N,
 *    "nonzero":N,"hash":"0x...","md5":"ok"}
 *
 * md5 is FLAC's own check of the decoded PCM against the MD5 the encoder
 * stored ("ok", "mismatch", "absent"; "n/a" for WAV). Only stereo, 16-24
 * bits is hashed; anything else prints {"error": ...} and exits 2.
 */
#include <FLAC/stream_decoder.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static uint64_t acc, nonzero, frames;
static unsigned rate, bits, channels;
static int bad;
static char err[128];

static inline uint32_t fmix32(uint32_t h)
{
	h ^= h >> 16;
	h *= 0x85ebca6bu;
	h ^= h >> 13;
	h *= 0xc2b2ae35u;
	h ^= h >> 16;
	return h;
}

static inline void add(int32_t s, unsigned ch)
{
	uint32_t w = ((uint32_t)s << (24 - bits)) & 0xffffff;

	if (w) {
		acc += fmix32(w | ch << 24);
		nonzero++;
	}
}

static int check_format(void)
{
	if (channels != 2 || bits < 16 || bits > 24) {
		snprintf(err, sizeof(err), "%u channels, %u bits: not hashed", channels, bits);
		return -1;
	}
	return 0;
}

/* ---- FLAC ---- */

static FLAC__StreamDecoderWriteStatus
on_write(const FLAC__StreamDecoder *d, const FLAC__Frame *f,
	 const FLAC__int32 *const buf[], void *u)
{
	(void)d; (void)u;
	if (bad)
		return FLAC__STREAM_DECODER_WRITE_STATUS_ABORT;
	if (!bits) {
		/* no STREAMINFO seen (shouldn't happen): take the frame header */
		bits = f->header.bits_per_sample;
		channels = f->header.channels;
		rate = f->header.sample_rate;
	}
	if (f->header.channels != channels || f->header.bits_per_sample != bits) {
		snprintf(err, sizeof(err), "format changes mid-stream");
		bad = 1;
		return FLAC__STREAM_DECODER_WRITE_STATUS_ABORT;
	}
	if (check_format()) {
		bad = 1;
		return FLAC__STREAM_DECODER_WRITE_STATUS_ABORT;
	}
	for (unsigned i = 0; i < f->header.blocksize; i++) {
		add(buf[0][i], 0);
		add(buf[1][i], 1);
	}
	frames += f->header.blocksize;
	return FLAC__STREAM_DECODER_WRITE_STATUS_CONTINUE;
}

static int md5_present;

static void on_meta(const FLAC__StreamDecoder *d, const FLAC__StreamMetadata *m, void *u)
{
	(void)d; (void)u;
	if (m->type == FLAC__METADATA_TYPE_STREAMINFO) {
		rate = m->data.stream_info.sample_rate;
		bits = m->data.stream_info.bits_per_sample;
		channels = m->data.stream_info.channels;
		for (int i = 0; i < 16; i++)
			md5_present |= m->data.stream_info.md5sum[i];
	}
}

static void on_error(const FLAC__StreamDecoder *d, FLAC__StreamDecoderErrorStatus s, void *u)
{
	(void)d; (void)u;
	snprintf(err, sizeof(err), "decode error: %s", FLAC__StreamDecoderErrorStatusString[s]);
	bad = 1;
}

/* The input starts with the bytes main() already read to sniff it. */
static FILE *src;
static unsigned char pre[4];
static size_t pre_n;

static FLAC__StreamDecoderReadStatus
on_read(const FLAC__StreamDecoder *d, FLAC__byte b[], size_t *n, void *u)
{
	size_t got = 0;

	(void)d; (void)u;
	while (pre_n && got < *n) {
		b[got++] = pre[0];
		memmove(pre, pre + 1, --pre_n);
	}
	got += fread(b + got, 1, *n - got, src);
	*n = got;
	if (got)
		return FLAC__STREAM_DECODER_READ_STATUS_CONTINUE;
	return ferror(src) ? FLAC__STREAM_DECODER_READ_STATUS_ABORT
			   : FLAC__STREAM_DECODER_READ_STATUS_END_OF_STREAM;
}

static FLAC__bool on_eof(const FLAC__StreamDecoder *d, void *u)
{
	(void)d; (void)u;
	return !pre_n && feof(src);
}

static const char *do_flac(FILE *in, const unsigned char *head)
{
	FLAC__StreamDecoder *d = FLAC__stream_decoder_new();
	const char *md5;

	src = in;
	memcpy(pre, head, 4);
	pre_n = 4;
	FLAC__stream_decoder_set_md5_checking(d, true);
	if (FLAC__stream_decoder_init_stream(d, on_read, NULL, NULL, NULL, on_eof,
					     on_write, on_meta, on_error, NULL) !=
	    FLAC__STREAM_DECODER_INIT_STATUS_OK) {
		snprintf(err, sizeof(err), "libFLAC init failed");
		bad = 1;
		return NULL;
	}
	if (!FLAC__stream_decoder_process_until_end_of_stream(d) && !bad) {
		snprintf(err, sizeof(err), "decode failed: %s",
			 FLAC__stream_decoder_get_resolved_state_string(d));
		bad = 1;
	}
	/* finish() returns false when the MD5 doesn't match */
	md5 = FLAC__stream_decoder_finish(d) ? (md5_present ? "ok" : "absent") : "mismatch";
	FLAC__stream_decoder_delete(d);
	return md5;
}

/* ---- WAV ---- */

static uint32_t le32(const unsigned char *p) { return p[0] | p[1] << 8 | p[2] << 16 | (uint32_t)p[3] << 24; }
static uint16_t le16(const unsigned char *p) { return p[0] | p[1] << 8; }

static void do_wav(FILE *in, const unsigned char *head)
{
	unsigned char h[8], fmt[40], buf[6 * 4096];
	unsigned container = 0;
	uint32_t size;

	(void)head;
	for (;;) {
		if (fread(h, 1, 8, in) != 8) {
			snprintf(err, sizeof(err), "no data chunk");
			bad = 1;
			return;
		}
		size = le32(h + 4);
		if (!memcmp(h, "fmt ", 4)) {
			unsigned n = size < sizeof(fmt) ? size : sizeof(fmt);
			uint16_t tag;

			if (size < 16 || fread(fmt, 1, n, in) != n) {
				snprintf(err, sizeof(err), "bad fmt chunk");
				bad = 1;
				return;
			}
			for (uint32_t i = n; i < size + (size & 1); i++)
				fgetc(in);
			tag = le16(fmt);
			channels = le16(fmt + 2);
			rate = le32(fmt + 4);
			container = le16(fmt + 14);
			bits = container;
			if (tag == 0xfffe && n >= 24)
				bits = le16(fmt + 18), tag = le16(fmt + 24);
			if (tag != 1 || (container != 16 && container != 24)) {
				snprintf(err, sizeof(err), "WAV format %u, %u-bit container: not hashed", tag, container);
				bad = 1;
				return;
			}
		} else if (!memcmp(h, "data", 4)) {
			break;
		} else {
			for (uint32_t i = 0; i < size + (size & 1); i++)
				if (fgetc(in) == EOF)
					break;
		}
	}
	if (!container || check_format()) {
		if (!err[0])
			snprintf(err, sizeof(err), "no fmt chunk");
		bad = 1;
		return;
	}
	{
		unsigned bps = container / 8, fsz = 2 * bps;
		uint64_t left = size;
		size_t n;

		while (left >= fsz && (n = fread(buf, 1, left < sizeof(buf) ? left - left % fsz : sizeof(buf) - sizeof(buf) % fsz, in)) >= fsz) {
			n -= n % fsz;
			for (size_t i = 0; i < n; i += fsz) {
				for (unsigned c = 0; c < 2; c++) {
					const unsigned char *p = buf + i + c * bps;
					int32_t s = bps == 2 ? (int16_t)le16(p)
						: (int32_t)((uint32_t)p[0] << 8 | (uint32_t)p[1] << 16 | (uint32_t)p[2] << 24) >> 8;
					/* only the top `bits` bits of the container count */
					add(s >> (container - bits), c);
				}
				frames++;
			}
			left -= n;
		}
	}
}

int main(int argc, char **argv)
{
	FILE *in = stdin;
	unsigned char head[12];
	const char *fmtname, *md5 = "n/a";

	if (argc > 1 && strcmp(argv[1], "-")) {
		in = fopen(argv[1], "rb");
		if (!in) {
			perror(argv[1]);
			return 1;
		}
	}
	if (fread(head, 1, 4, in) != 4) {
		printf("{\"error\": \"empty input\"}\n");
		return 2;
	}
	if (!memcmp(head, "fLaC", 4) || !memcmp(head, "ID3", 3)) {
		fmtname = "flac";
		md5 = do_flac(in, head);
	} else if (!memcmp(head, "RIFF", 4)) {
		fmtname = "wav";
		if (fread(head + 4, 1, 8, in) != 8 || memcmp(head + 8, "WAVE", 4)) {
			printf("{\"error\": \"not a WAVE file\"}\n");
			return 2;
		}
		do_wav(in, head);
	} else {
		printf("{\"error\": \"not FLAC or WAV\"}\n");
		return 2;
	}
	if (bad) {
		printf("{\"error\": \"%s\"}\n", err);
		return 2;
	}
	printf("{\"format\": \"%s\", \"rate\": %u, \"bits\": %u, \"channels\": %u, "
	       "\"frames\": %" PRIu64 ", \"nonzero\": %" PRIu64 ", \"hash\": \"0x%016" PRIx64 "\", "
	       "\"md5\": \"%s\"}\n",
	       fmtname, rate, bits, channels, frames, nonzero, acc, md5 ? md5 : "n/a");
	return 0;
}
