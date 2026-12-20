/*
 * make-dop-test: write a DSD64 test tone as a DoP WAV (DSD over PCM).
 *
 *   cc -O2 -o make-dop-test make-dop-test.c -lm
 *   ./make-dop-test dop64_1k.wav [seconds]
 *
 * A 1 kHz sine at -8 dB (DSD 0 dB = 50 % modulation, SACD convention) is
 * turned into a 2.8224 MHz 1-bit stream by a 2nd-order sigma-delta
 * modulator, then packed as DoP (v1.1): each 24-bit PCM sample at
 * 176.4 kHz carries 16 DSD bits (oldest bit in the MSB) under a marker byte
 * that alternates 0x05 / 0xFA from one frame to the next, on both channels.
 *
 * Play it bit-perfect (mdac-play takes 24-bit WAV at 176.4 kHz unchanged).
 * A DAC that knows DoP shows DSD and plays the tone. One that doesn't plays
 * it as PCM: a faint hiss, since the marker byte keeps the samples near
 * +/-5 % of full scale. Start with the volume low.
 */
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#define FS_DSD 2822400.0
#define FS_PCM 176400

static void le16(FILE *f, unsigned v) { fputc(v & 255, f); fputc(v >> 8 & 255, f); }
static void le32(FILE *f, uint32_t v) { le16(f, v & 0xffff); le16(f, v >> 16); }

/*
 * 2nd-order modulator (Boser-Wooley: two integrators with 0.5 gains),
 * stable for inputs well below full scale; about 85 dB of in-band SNR at
 * DSD64's 64x oversampling, plenty for a test tone.
 */
struct sdm { double i1, i2; };

static int sdm_step(struct sdm *m, double x)
{
	int bit = m->i2 >= 0;
	double v = bit ? 1.0 : -1.0;

	m->i1 += 0.5 * (x - v);
	m->i2 += 0.5 * (m->i1 - v);
	return bit;
}

int main(int argc, char **argv)
{
	double secs = argc > 2 ? atof(argv[2]) : 20.0;
	uint32_t frames = (uint32_t)(secs * FS_PCM);
	uint32_t data = frames * 6;
	struct sdm m[2] = { 0 };
	const double amp = 0.5 * pow(10.0, -8.0 / 20.0);
	uint64_t n = 0;
	FILE *f;

	if (argc < 2) {
		fprintf(stderr, "usage: %s OUT.wav [seconds]\n", argv[0]);
		return 1;
	}
	f = fopen(argv[1], "wb");
	if (!f) {
		perror(argv[1]);
		return 1;
	}
	fwrite("RIFF", 1, 4, f); le32(f, 36 + data); fwrite("WAVE", 1, 4, f);
	fwrite("fmt ", 1, 4, f); le32(f, 16); le16(f, 1); le16(f, 2);
	le32(f, FS_PCM); le32(f, FS_PCM * 6); le16(f, 6); le16(f, 24);
	fwrite("data", 1, 4, f); le32(f, data);

	for (uint32_t i = 0; i < frames; i++) {
		unsigned marker = i & 1 ? 0xFA : 0x05;
		uint16_t w[2] = { 0, 0 };

		for (int b = 0; b < 16; b++, n++) {
			double x = amp * sin(2 * M_PI * 1000.0 * n / FS_DSD);
			for (int c = 0; c < 2; c++)
				w[c] = w[c] << 1 | sdm_step(&m[c], x);
		}
		for (int c = 0; c < 2; c++) {
			uint32_t s = marker << 16 | w[c];
			fputc(s & 255, f); fputc(s >> 8 & 255, f); fputc(s >> 16, f);
		}
	}
	fclose(f);
	return 0;
}
