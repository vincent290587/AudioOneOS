// SPDX-License-Identifier: MIT
/*
 * pulse_alsa: a minimal libpulse.so.0 for Spotify Soloist on AudioOne.
 *
 * Soloist plays only through PipeWire or PulseAudio. This library gives it
 * the part of the PulseAudio client API it uses, and plays the stream
 * straight into an ALSA device (default hw:Loopback,0,2, audiohub's
 * "spotify" source) at the stream's own rate, as S32_LE:
 *   - samples are never scaled, mixed or resampled: integer formats are
 *     shifted, FLOAT32 is multiplied by 2^31 (exact for 24-bit content);
 *   - volume requests are logged and ignored (bit-perfect: the volume is
 *     the amplifier's);
 *   - every sample is checked against the 16- and 24-bit grids: on a
 *     lossless track, a sample off its grid means Soloist changed it
 *     (volume, loudness normalisation, resampling);
 *   - the samples played are summed with the hash of audio_fpga's S/PDIF
 *     monitor (spdif_mon, pcmhash.c): over a window that starts and ends in
 *     silence, the monitor's sum on the wire must equal ours.
 *
 * The loopback must keep running across short pauses and start ahead of the
 * music: audiohub routes it only while it runs, and the first moments after
 * it starts are lost while alsaloop starts. So, once the stream has played:
 *   - corked (paused), it is kept running with digital silence for
 *     PULSE_ALSA_HOLD seconds (default 120), then stopped;
 *   - started after a stop of more than a second, it gets PULSE_ALSA_LEADIN
 *     ms (default 1500) of silence ahead of the music.
 * Silence adds nothing to the hash (zero samples aren't summed).
 *
 * Environment: PULSE_ALSA_DEVICE (ALSA device), PULSE_ALSA_STATUS (JSON file
 * with the stream state, grid counters and hash, rewritten every second),
 * PULSE_ALSA_DEBUG=1 (log every call).
 */
#define _GNU_SOURCE
#include <alsa/asoundlib.h>
#include <errno.h>
#include <math.h>
#include <pthread.h>
#include <pulse/pulseaudio.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/time.h>
#include <time.h>

#define EXPORT __attribute__((visibility("default")))

static int debug;

static void logm(const char *fmt, ...)
{
	va_list ap;
	va_start(ap, fmt);
	fputs("pulse_alsa: ", stderr);
	vfprintf(stderr, fmt, ap);
	fputc('\n', stderr);
	va_end(ap);
}
#define DBG(...) do { if (debug) logm(__VA_ARGS__); } while (0)

/* ------------------------------------------------------------ mainloop --- */

struct job {
	struct job *next;
	void (*fn)(struct job *);
	pa_operation *op;
	void *obj;
	void *cb;
	void *ud;
	int arg;
};

struct pa_threaded_mainloop {
	pthread_mutex_t m;
	pthread_cond_t c;	/* pa_threaded_mainloop_signal/wait */
	pthread_cond_t q;	/* wakes the loop thread */
	pthread_t th;
	int run, started;
	struct job *head, *tail;
	pa_mainloop_api api;
	pa_stream *streams;	/* one list of live streams to service */
};

struct pa_operation {
	int ref;
	pa_operation_state_t state;
};

struct pa_context {
	int ref;
	pa_threaded_mainloop *ml;
	pa_context_state_t state;
	pa_context_notify_cb_t state_cb;
	void *state_ud;
	pa_context_subscribe_cb_t sub_cb;
	void *sub_ud;
	pa_cvolume vol;
	int err;
};

struct pa_stream {
	int ref;
	pa_context *ctx;
	pa_stream *next;	/* in ml->streams while connected */
	pa_sample_spec ss;
	size_t in_frame;	/* client bytes per frame */
	pa_stream_state_t state;
	pa_stream_notify_cb_t state_cb, started_cb, underflow_cb;
	void *state_ud, *started_ud, *underflow_ud;
	snd_pcm_t *pcm;
	snd_pcm_uframes_t buffer, period;
	int corked, was_running;
	int32_t *pend;		/* converted frames ALSA has not taken yet */
	uint64_t *pend_h;	/* their hash contributions */
	uint8_t *pend_z;	/* and non-zero sample counts */
	size_t pend_n, pend_cap;
	int played;		/* real frames went to ALSA since the last stop */
	snd_pcm_uframes_t leadin;	/* silence still to send ahead */
	double stopped_at;	/* when the PCM stopped running (0: running) */
	double hold_until;	/* corked: silence until then */
	int64_t written;	/* client bytes written */
	pa_timing_info ti;
	time_t last_report;
};

/* Counters for the stream's life and across streams (status file). */
static struct {
	unsigned long long n, off16, off24, clipped;
	uint64_t acc, nz;		/* hash of the samples written */
} tot;

/* Hash of the frames given to ALSA, and the per-frame contributions of
 * the last RING of them in ALSA order (silence included): those still in
 * the ALSA buffer aren't played yet; dropped ones never are. */
#define RING (1u << 16)
static struct { uint64_t h; uint8_t nz; } ring[RING];
static uint32_t ring_head;	/* next slot */
static uint64_t alsa_acc, alsa_nz;

static double hold_s = 120, leadin_s = 1.5;

static double mono(void)
{
	struct timespec t;
	clock_gettime(CLOCK_MONOTONIC, &t);
	return t.tv_sec + t.tv_nsec / 1e9;
}

static inline uint32_t fmix32(uint32_t h)
{
	h ^= h >> 16;
	h *= 0x85ebca6bu;
	h ^= h >> 13;
	h *= 0xc2b2ae35u;
	h ^= h >> 16;
	return h;
}

/* sum of the contributions of the newest q frames given to ALSA */
static void ring_tail(size_t q, uint64_t *acc, uint64_t *nz)
{
	uint64_t a = 0, n = 0;
	if (q > RING)
		q = RING;
	for (size_t i = 1; i <= q; i++) {
		uint32_t k = (ring_head - i) & (RING - 1);
		a += ring[k].h;
		n += ring[k].nz;
	}
	*acc = a;
	*nz = n;
}

static void *xcalloc(size_t n)
{
	void *p = calloc(1, n);
	if (!p)
		abort();
	return p;
}

static pa_operation *op_new(void)
{
	pa_operation *o = xcalloc(sizeof(*o));
	o->ref = 1;
	o->state = PA_OPERATION_RUNNING;
	return o;
}

/* queue a callback to run on the loop thread, as PulseAudio does */
static void enqueue(pa_threaded_mainloop *ml, void (*fn)(struct job *),
		    pa_operation *op, void *obj, void *cb, void *ud, int arg)
{
	struct job *j = xcalloc(sizeof(*j));
	j->fn = fn; j->op = op; j->obj = obj; j->cb = cb; j->ud = ud; j->arg = arg;
	if (op)
		op->ref++;
	pthread_mutex_lock(&ml->m);
	if (ml->tail)
		ml->tail->next = j;
	else
		ml->head = j;
	ml->tail = j;
	pthread_cond_signal(&ml->q);
	pthread_mutex_unlock(&ml->m);
}

static void stream_service(pa_stream *s);
static snd_pcm_sframes_t queued_frames(pa_stream *s);
static void status_write(pa_stream *s, int running);
static void stream_unref_locked(pa_stream *s);
static void context_unref_locked(pa_context *c);

static void *loop_thread(void *arg)
{
	pa_threaded_mainloop *ml = arg;
	pthread_mutex_lock(&ml->m);
	while (ml->run) {
		struct job *j = ml->head;
		ml->head = ml->tail = NULL;
		while (j) {
			struct job *n = j->next;
			j->fn(j);
			if (j->op) {
				j->op->state = PA_OPERATION_DONE;
				pa_operation_unref(j->op);
			}
			free(j);
			j = n;
		}
		for (pa_stream *s = ml->streams; s; s = s->next)
			stream_service(s);
		if (!ml->head) {
			struct timespec ts;
			clock_gettime(CLOCK_REALTIME, &ts);
			ts.tv_nsec += 5 * 1000000;
			if (ts.tv_nsec >= 1000000000) {
				ts.tv_sec++;
				ts.tv_nsec -= 1000000000;
			}
			pthread_cond_timedwait(&ml->q, &ml->m, &ts);
		}
	}
	pthread_mutex_unlock(&ml->m);
	return NULL;
}

EXPORT pa_threaded_mainloop *pa_threaded_mainloop_new(void)
{
	pa_threaded_mainloop *ml = xcalloc(sizeof(*ml));
	pthread_mutexattr_t a;
	debug = getenv("PULSE_ALSA_DEBUG") && *getenv("PULSE_ALSA_DEBUG") == '1';
	if (getenv("PULSE_ALSA_HOLD"))
		hold_s = atof(getenv("PULSE_ALSA_HOLD"));
	if (getenv("PULSE_ALSA_LEADIN"))
		leadin_s = atof(getenv("PULSE_ALSA_LEADIN")) / 1000.0;
	pthread_mutexattr_init(&a);
	pthread_mutexattr_settype(&a, PTHREAD_MUTEX_RECURSIVE);
	pthread_mutex_init(&ml->m, &a);
	pthread_cond_init(&ml->c, NULL);
	pthread_cond_init(&ml->q, NULL);
	DBG("mainloop new");
	return ml;
}

EXPORT int pa_threaded_mainloop_start(pa_threaded_mainloop *ml)
{
	ml->run = 1;
	if (pthread_create(&ml->th, NULL, loop_thread, ml))
		return -1;
	ml->started = 1;
	return 0;
}

EXPORT void pa_threaded_mainloop_stop(pa_threaded_mainloop *ml)
{
	if (!ml->started)
		return;
	pthread_mutex_lock(&ml->m);
	ml->run = 0;
	pthread_cond_signal(&ml->q);
	pthread_mutex_unlock(&ml->m);
	pthread_join(ml->th, NULL);
	ml->started = 0;
}

EXPORT void pa_threaded_mainloop_free(pa_threaded_mainloop *ml)
{
	pa_threaded_mainloop_stop(ml);
	free(ml);
}

EXPORT void pa_threaded_mainloop_lock(pa_threaded_mainloop *ml) { pthread_mutex_lock(&ml->m); }
EXPORT void pa_threaded_mainloop_unlock(pa_threaded_mainloop *ml) { pthread_mutex_unlock(&ml->m); }
EXPORT void pa_threaded_mainloop_wait(pa_threaded_mainloop *ml) { pthread_cond_wait(&ml->c, &ml->m); }
EXPORT void pa_threaded_mainloop_signal(pa_threaded_mainloop *ml, int wait_for_accept)
{
	(void)wait_for_accept;
	pthread_cond_broadcast(&ml->c);
}
EXPORT pa_mainloop_api *pa_threaded_mainloop_get_api(pa_threaded_mainloop *ml) { return &ml->api; }

static pa_threaded_mainloop *ml_of(pa_mainloop_api *api)
{
	return (pa_threaded_mainloop *)((char *)api - offsetof(pa_threaded_mainloop, api));
}

/* ----------------------------------------------------------- operation --- */

EXPORT pa_operation_state_t pa_operation_get_state(const pa_operation *o) { return o->state; }
EXPORT void pa_operation_unref(pa_operation *o)
{
	if (o && --o->ref == 0)
		free(o);
}

/* ------------------------------------------------------------- context --- */

static void j_ctx_state(struct job *j)
{
	pa_context *c = j->obj;
	c->state = j->arg;
	if (c->state_cb)
		c->state_cb(c, c->state_ud);
	context_unref_locked(c);
}

static void ctx_set_state(pa_context *c, pa_context_state_t st)
{
	c->ref++;
	enqueue(c->ml, j_ctx_state, NULL, c, NULL, NULL, st);
}

EXPORT pa_context *pa_context_new(pa_mainloop_api *api, const char *name)
{
	pa_context *c = xcalloc(sizeof(*c));
	c->ref = 1;
	c->ml = ml_of(api);
	c->state = PA_CONTEXT_UNCONNECTED;
	pa_cvolume_set(&c->vol, 2, PA_VOLUME_NORM);
	DBG("context new '%s'", name ? name : "");
	return c;
}

EXPORT int pa_context_connect(pa_context *c, const char *server, pa_context_flags_t f,
			      const pa_spawn_api *api)
{
	(void)server; (void)f; (void)api;
	c->state = PA_CONTEXT_CONNECTING;
	ctx_set_state(c, PA_CONTEXT_READY);
	return 0;
}

EXPORT void pa_context_disconnect(pa_context *c)
{
	if (c->state == PA_CONTEXT_TERMINATED)
		return;
	c->state = PA_CONTEXT_TERMINATED;
	ctx_set_state(c, PA_CONTEXT_TERMINATED);
}

static void context_unref_locked(pa_context *c)
{
	if (--c->ref == 0)
		free(c);
}

EXPORT void pa_context_unref(pa_context *c)
{
	pa_threaded_mainloop *ml = c->ml;
	pthread_mutex_lock(&ml->m);
	context_unref_locked(c);
	pthread_mutex_unlock(&ml->m);
}

EXPORT pa_context_state_t pa_context_get_state(const pa_context *c) { return c->state; }
EXPORT int pa_context_errno(const pa_context *c) { return c->err; }

EXPORT void pa_context_set_state_callback(pa_context *c, pa_context_notify_cb_t cb, void *ud)
{
	c->state_cb = cb;
	c->state_ud = ud;
}

EXPORT void pa_context_set_subscribe_callback(pa_context *c, pa_context_subscribe_cb_t cb, void *ud)
{
	c->sub_cb = cb;
	c->sub_ud = ud;
}

static void j_ctx_success(struct job *j)
{
	if (j->cb)
		((pa_context_success_cb_t)j->cb)(j->obj, 1, j->ud);
	context_unref_locked(j->obj);
}

EXPORT pa_operation *pa_context_subscribe(pa_context *c, pa_subscription_mask_t m,
					  pa_context_success_cb_t cb, void *ud)
{
	pa_operation *o = op_new();
	(void)m;
	c->ref++;
	enqueue(c->ml, j_ctx_success, o, c, cb, ud, 0);
	return o;
}

static void j_sink_input_info(struct job *j)
{
	pa_context *c = j->obj;
	pa_sink_input_info_cb_t cb = j->cb;
	if (cb) {
		pa_sink_input_info i;
		memset(&i, 0, sizeof(i));
		i.index = j->arg;
		i.name = "Soloist";
		i.sample_spec.format = PA_SAMPLE_FLOAT32LE;
		i.sample_spec.rate = 44100;
		i.sample_spec.channels = 2;
		i.channel_map.channels = 2;
		i.channel_map.map[0] = PA_CHANNEL_POSITION_FRONT_LEFT;
		i.channel_map.map[1] = PA_CHANNEL_POSITION_FRONT_RIGHT;
		i.volume = c->vol;
		i.resample_method = "none";
		i.driver = "pulse_alsa";
		i.has_volume = 1;
		i.volume_writable = 1;
		cb(c, &i, 0, j->ud);
		cb(c, NULL, 1, j->ud);
	}
	context_unref_locked(c);
}

EXPORT pa_operation *pa_context_get_sink_input_info(pa_context *c, uint32_t idx,
						    pa_sink_input_info_cb_t cb, void *ud)
{
	pa_operation *o = op_new();
	c->ref++;
	enqueue(c->ml, j_sink_input_info, o, c, cb, ud, idx);
	return o;
}

EXPORT pa_operation *pa_context_set_sink_input_volume(pa_context *c, uint32_t idx,
						      const pa_cvolume *v,
						      pa_context_success_cb_t cb, void *ud)
{
	pa_operation *o = op_new();
	(void)idx;
	if (v) {
		c->vol = *v;
		logm("volume request %u%% ignored (samples pass unscaled)",
		     (unsigned)((pa_cvolume_avg(v) * 100ULL + PA_VOLUME_NORM / 2) / PA_VOLUME_NORM));
	}
	c->ref++;
	enqueue(c->ml, j_ctx_success, o, c, cb, ud, 0);
	return o;
}

/* ---------------------------------------------------------------- misc --- */

EXPORT pa_proplist *pa_proplist_new(void) { return xcalloc(1); }
EXPORT void pa_proplist_free(pa_proplist *p) { free(p); }
EXPORT int pa_proplist_sets(pa_proplist *p, const char *k, const char *v)
{
	(void)p;
	DBG("proplist %s=%s", k, v);
	return 0;
}

EXPORT const char *pa_strerror(int e)
{
	switch (e) {
	case 0: return "OK";
	case PA_ERR_CONNECTIONREFUSED: return "Connection refused";
	case PA_ERR_NOTSUPPORTED: return "Not supported";
	case PA_ERR_BUSY: return "Device or resource busy";
	case PA_ERR_INVALID: return "Invalid argument";
	default: return "Error";
	}
}

EXPORT struct timeval *pa_gettimeofday(struct timeval *tv)
{
	gettimeofday(tv, NULL);
	return tv;
}

EXPORT pa_usec_t pa_timeval_diff(const struct timeval *a, const struct timeval *b)
{
	int64_t d = ((int64_t)a->tv_sec - b->tv_sec) * 1000000LL +
		    ((int64_t)a->tv_usec - b->tv_usec);
	return d < 0 ? -d : d;
}

EXPORT pa_cvolume *pa_cvolume_set(pa_cvolume *a, unsigned ch, pa_volume_t v)
{
	if (ch > PA_CHANNELS_MAX)
		ch = PA_CHANNELS_MAX;
	a->channels = ch;
	for (unsigned i = 0; i < ch; i++)
		a->values[i] = v;
	return a;
}

EXPORT pa_volume_t pa_cvolume_avg(const pa_cvolume *a)
{
	uint64_t sum = 0;
	if (!a->channels)
		return PA_VOLUME_MUTED;
	for (unsigned i = 0; i < a->channels; i++)
		sum += a->values[i];
	return sum / a->channels;
}

static size_t sample_bytes(pa_sample_format_t f)
{
	switch (f) {
	case PA_SAMPLE_S16LE: return 2;
	case PA_SAMPLE_S24LE: return 3;
	case PA_SAMPLE_S24_32LE:
	case PA_SAMPLE_S32LE:
	case PA_SAMPLE_FLOAT32LE: return 4;
	default: return 0;
	}
}

EXPORT size_t pa_usec_to_bytes(pa_usec_t t, const pa_sample_spec *ss)
{
	size_t fs = sample_bytes(ss->format) * ss->channels;
	return (size_t)(t * ss->rate / PA_USEC_PER_SEC) * fs;
}

/* -------------------------------------------------------------- stream --- */

static const char *fmt_name(pa_sample_format_t f)
{
	switch (f) {
	case PA_SAMPLE_S16LE: return "S16LE";
	case PA_SAMPLE_S24LE: return "S24LE";
	case PA_SAMPLE_S24_32LE: return "S24_32LE";
	case PA_SAMPLE_S32LE: return "S32LE";
	case PA_SAMPLE_FLOAT32LE: return "FLOAT32LE";
	default: return "unsupported";
	}
}

static pa_stream *stream_new(pa_context *c, const char *name, const pa_sample_spec *ss)
{
	pa_stream *s;
	if (!sample_bytes(ss->format) || ss->channels != 2 || !ss->rate) {
		logm("stream '%s': %s %u Hz %u ch not supported", name ? name : "",
		     fmt_name(ss->format), ss->rate, ss->channels);
		c->err = PA_ERR_NOTSUPPORTED;
		return NULL;
	}
	s = xcalloc(sizeof(*s));
	s->ref = 1;
	s->ctx = c;
	c->ref++;
	s->ss = *ss;
	s->in_frame = sample_bytes(ss->format) * ss->channels;
	s->state = PA_STREAM_UNCONNECTED;
	logm("stream '%s': %s %u Hz %u ch", name ? name : "", fmt_name(ss->format),
	     ss->rate, ss->channels);
	return s;
}

EXPORT pa_stream *pa_stream_new(pa_context *c, const char *name, const pa_sample_spec *ss,
				const pa_channel_map *map)
{
	(void)map;
	return stream_new(c, name, ss);
}

EXPORT pa_stream *pa_stream_new_with_proplist(pa_context *c, const char *name,
					      const pa_sample_spec *ss,
					      const pa_channel_map *map, pa_proplist *p)
{
	(void)map; (void)p;
	return stream_new(c, name, ss);
}

static void j_stream_notify(struct job *j)
{
	pa_stream *s = j->obj;
	if (j->arg >= 0)
		s->state = j->arg;
	if (j->cb)
		((pa_stream_notify_cb_t)j->cb)(s, j->ud);
	stream_unref_locked(s);
}

/* run a stream callback on the loop thread (call with the lock held) */
static void stream_notify(pa_stream *s, pa_stream_notify_cb_t cb, void *ud, int state)
{
	s->ref++;
	enqueue(s->ctx->ml, j_stream_notify, NULL, s, cb, ud, state);
}

static int pcm_open(pa_stream *s, const pa_buffer_attr *attr)
{
	const char *dev = getenv("PULSE_ALSA_DEVICE");
	snd_pcm_hw_params_t *hw;
	snd_pcm_sw_params_t *sw;
	unsigned rate = s->ss.rate;
	snd_pcm_uframes_t want, start;
	int e;

	if (!dev || !*dev)
		dev = "hw:Loopback,0,2";
	e = snd_pcm_open(&s->pcm, dev, SND_PCM_STREAM_PLAYBACK, SND_PCM_NONBLOCK);
	if (e < 0) {
		logm("open %s: %s", dev, snd_strerror(e));
		return e;
	}
	snd_pcm_hw_params_alloca(&hw);
	snd_pcm_hw_params_any(s->pcm, hw);
	if ((e = snd_pcm_hw_params_set_rate_resample(s->pcm, hw, 0)) < 0 ||
	    (e = snd_pcm_hw_params_set_access(s->pcm, hw, SND_PCM_ACCESS_RW_INTERLEAVED)) < 0 ||
	    (e = snd_pcm_hw_params_set_format(s->pcm, hw, SND_PCM_FORMAT_S32_LE)) < 0 ||
	    (e = snd_pcm_hw_params_set_channels(s->pcm, hw, 2)) < 0 ||
	    (e = snd_pcm_hw_params_set_rate(s->pcm, hw, rate, 0)) < 0) {
		logm("%s: S32_LE %u Hz stereo: %s", dev, rate, snd_strerror(e));
		goto fail;
	}
	/* buffer: the client's target length, 100..500 ms; 10 ms periods */
	want = rate / 4;
	if (attr && attr->tlength != (uint32_t)-1 && attr->tlength)
		want = attr->tlength / s->in_frame;
	if (want < rate / 10)
		want = rate / 10;
	if (want > rate / 2)
		want = rate / 2;
	s->period = rate / 100;
	snd_pcm_hw_params_set_period_size_near(s->pcm, hw, &s->period, NULL);
	s->buffer = want;
	snd_pcm_hw_params_set_buffer_size_near(s->pcm, hw, &s->buffer);
	if ((e = snd_pcm_hw_params(s->pcm, hw)) < 0) {
		logm("%s: hw params: %s", dev, snd_strerror(e));
		goto fail;
	}
	snd_pcm_hw_params_get_period_size(hw, &s->period, NULL);
	snd_pcm_hw_params_get_buffer_size(hw, &s->buffer);

	/* start once the client's prebuffer (default: half the buffer) is in */
	start = s->buffer / 2;
	if (attr && attr->prebuf != (uint32_t)-1)
		start = attr->prebuf / s->in_frame;
	if (start < s->period)
		start = s->period;
	if (start > s->buffer)
		start = s->buffer;
	snd_pcm_sw_params_alloca(&sw);
	snd_pcm_sw_params_current(s->pcm, sw);
	snd_pcm_sw_params_set_start_threshold(s->pcm, sw, start);
	snd_pcm_sw_params_set_avail_min(s->pcm, sw, s->period);
	if ((e = snd_pcm_sw_params(s->pcm, sw)) < 0) {
		logm("%s: sw params: %s", dev, snd_strerror(e));
		goto fail;
	}
	logm("%s: S32_LE %u Hz, buffer %lu, period %lu, start %lu frames", dev, rate,
	     (unsigned long)s->buffer, (unsigned long)s->period, (unsigned long)start);
	return 0;
fail:
	snd_pcm_close(s->pcm);
	s->pcm = NULL;
	return e;
}

static snd_pcm_uframes_t alsa_queued(pa_stream *s)
{
	snd_pcm_sframes_t avail;
	if (!s->pcm)
		return 0;
	avail = snd_pcm_avail(s->pcm);
	if (avail < 0)
		return 0;		/* underrun: everything played */
	if ((snd_pcm_uframes_t)avail > s->buffer)
		avail = s->buffer;
	return s->buffer - avail;
}

static long long tick(void)
{
	struct timespec t;
	clock_gettime(CLOCK_MONOTONIC_COARSE, &t);	/* steps with jiffies */
	return t.tv_sec * 1000000000LL + t.tv_nsec;
}

/* Pause ALSA; returns the frames it still holds. The loopback plays a whole
 * tick at a time (10 ms, 441 frames), and once paused its position isn't
 * updated any more: so read it first, and again if a tick came in between. */
static snd_pcm_uframes_t pause_alsa(pa_stream *s)
{
	snd_pcm_uframes_t q = 0;
	for (int i = 0; i < 20; i++) {
		long long t = tick();
		q = alsa_queued(s);
		if (!s->pcm || snd_pcm_state(s->pcm) != SND_PCM_STATE_RUNNING ||
		    snd_pcm_pause(s->pcm, 1) < 0 || tick() == t)
			break;
		snd_pcm_pause(s->pcm, 0);
	}
	return q;
}

/* drop what ALSA holds: it never plays (call before snd_pcm_drop) */
static void drop_alsa(pa_stream *s)
{
	uint64_t qa, qn;
	ring_tail(pause_alsa(s), &qa, &qn);
	alsa_acc -= qa;
	alsa_nz -= qn;
}

static void drop_queued(pa_stream *s)
{
	drop_alsa(s);
	s->pend_n = 0;
}

static void pcm_close(pa_stream *s)
{
	pa_threaded_mainloop *ml = s->ctx->ml;
	if (!s->pcm)
		return;
	drop_queued(s);
	snd_pcm_drop(s->pcm);
	status_write(s, 0);	/* after the drop: nothing is queued any more */
	snd_pcm_close(s->pcm);
	s->pcm = NULL;
	for (pa_stream **pp = &ml->streams; *pp; pp = &(*pp)->next)
		if (*pp == s) {
			*pp = s->next;
			break;
		}
	s->next = NULL;
}

EXPORT int pa_stream_connect_playback(pa_stream *s, const char *dev, const pa_buffer_attr *attr,
				      pa_stream_flags_t flags, const pa_cvolume *vol,
				      pa_stream *sync)
{
	pa_threaded_mainloop *ml = s->ctx->ml;
	(void)dev; (void)vol; (void)sync;
	DBG("connect flags 0x%x tlength %d prebuf %d", flags, attr ? (int)attr->tlength : -1,
	    attr ? (int)attr->prebuf : -1);
	s->state = PA_STREAM_CREATING;
	if (pcm_open(s, attr) < 0) {
		s->ctx->err = PA_ERR_BUSY;
		stream_notify(s, s->state_cb, s->state_ud, PA_STREAM_FAILED);
		return 0;
	}
	s->corked = !!(flags & PA_STREAM_START_CORKED);
	s->stopped_at = -1e9;		/* the first start gets the lead-in */
	s->next = ml->streams;
	ml->streams = s;
	s->last_report = time(NULL);
	stream_notify(s, s->state_cb, s->state_ud, PA_STREAM_READY);
	return 0;
}

EXPORT int pa_stream_disconnect(pa_stream *s)
{
	pcm_close(s);
	if (s->state != PA_STREAM_TERMINATED && s->state != PA_STREAM_FAILED) {
		s->state = PA_STREAM_TERMINATED;
		stream_notify(s, s->state_cb, s->state_ud, PA_STREAM_TERMINATED);
	}
	return 0;
}

static void stream_unref_locked(pa_stream *s)
{
	if (--s->ref)
		return;
	pcm_close(s);
	context_unref_locked(s->ctx);
	free(s->pend);
	free(s->pend_h);
	free(s->pend_z);
	free(s);
}

EXPORT void pa_stream_unref(pa_stream *s)
{
	pa_threaded_mainloop *ml = s->ctx->ml;
	pthread_mutex_lock(&ml->m);
	stream_unref_locked(s);
	pthread_mutex_unlock(&ml->m);
}

EXPORT pa_stream_state_t pa_stream_get_state(const pa_stream *s) { return s->state; }
EXPORT uint32_t pa_stream_get_index(const pa_stream *s) { (void)s; return 1; }
EXPORT int pa_stream_is_corked(const pa_stream *s) { return s->corked; }

EXPORT void pa_stream_set_state_callback(pa_stream *s, pa_stream_notify_cb_t cb, void *ud)
{
	s->state_cb = cb; s->state_ud = ud;
}
EXPORT void pa_stream_set_started_callback(pa_stream *s, pa_stream_notify_cb_t cb, void *ud)
{
	s->started_cb = cb; s->started_ud = ud;
}
EXPORT void pa_stream_set_underflow_callback(pa_stream *s, pa_stream_notify_cb_t cb, void *ud)
{
	s->underflow_cb = cb; s->underflow_ud = ud;
}

static void status_write(pa_stream *s, int running)
{
	const char *path = getenv("PULSE_ALSA_STATUS");
	char tmp[512];
	FILE *f;
	if (!path || !*path)
		return;
	snprintf(tmp, sizeof(tmp), "%s.tmp", path);
	f = fopen(tmp, "w");
	if (!f)
		return;
	uint64_t qa, qn;
	ring_tail(alsa_queued(s), &qa, &qn);
	/* played: given to ALSA, minus what it still holds */
	fprintf(f, "{\"time\": %lld, \"format\": \"%s\", \"rate\": %u, \"playing\": %s, "
		"\"corked\": %s, \"samples\": %llu, \"off_grid_16\": %llu, "
		"\"off_grid_24\": %llu, \"clipped\": %llu, \"played_acc\": \"%016llx\", "
		"\"played_nz\": %llu}\n",
		(long long)time(NULL), fmt_name(s->ss.format), s->ss.rate,
		running ? "true" : "false", s->corked ? "true" : "false",
		tot.n, tot.off16, tot.off24, tot.clipped,
		(unsigned long long)(alsa_acc - qa),
		(unsigned long long)(alsa_nz - qn));
	fclose(f);
	rename(tmp, path);
}

static int32_t zeros[2 * 1024];

/* give ALSA n frames of silence; returns the frames taken */
static snd_pcm_uframes_t write_silence(pa_stream *s, snd_pcm_uframes_t n)
{
	snd_pcm_uframes_t done = 0;
	while (done < n) {
		snd_pcm_uframes_t k = n - done;
		snd_pcm_sframes_t w;
		if (k > 1024)
			k = 1024;
		w = snd_pcm_writei(s->pcm, zeros, k);
		if (w <= 0)
			break;
		for (snd_pcm_sframes_t i = 0; i < w; i++) {
			ring[ring_head].h = 0;
			ring[ring_head].nz = 0;
			ring_head = (ring_head + 1) & (RING - 1);
		}
		done += w;
	}
	return done;
}

/* give ALSA the pending frames it takes */
static void write_pending(pa_stream *s)
{
	while (s->pend_n) {
		snd_pcm_sframes_t w = snd_pcm_writei(s->pcm, s->pend, s->pend_n);
		if (w == -EAGAIN || w == 0)
			break;
		if (w < 0) {
			if (snd_pcm_recover(s->pcm, w, 1) < 0) {
				logm("write: %s", snd_strerror(w));
				s->pend_n = 0;
			}
			break;
		}
		for (snd_pcm_sframes_t i = 0; i < w; i++) {
			ring[ring_head].h = s->pend_h[i];
			ring[ring_head].nz = s->pend_z[i];
			ring_head = (ring_head + 1) & (RING - 1);
			alsa_acc += s->pend_h[i];
			alsa_nz += s->pend_z[i];
		}
		memmove(s->pend, s->pend + 2 * w, (s->pend_n - w) * 8);
		memmove(s->pend_h, s->pend_h + w, (s->pend_n - w) * 8);
		memmove(s->pend_z, s->pend_z + w, s->pend_n - w);
		s->pend_n -= w;
		s->played = 1;
	}
}

/* feed ALSA; watch start/underrun/hold (lock held) */
static void stream_service(pa_stream *s)
{
	snd_pcm_state_t st;
	time_t now;
	double t = mono();
	if (!s->pcm)
		return;
	st = snd_pcm_state(s->pcm);
	if (st == SND_PCM_STATE_XRUN) {
		snd_pcm_prepare(s->pcm);
		DBG("underrun");
		if (s->underflow_cb)
			stream_notify(s, s->underflow_cb, s->underflow_ud, -1);
		st = snd_pcm_state(s->pcm);
	}
	if (s->corked) {
		if (s->played && t < s->hold_until) {
			/* hold: keep a few periods of silence queued */
			snd_pcm_uframes_t q = alsa_queued(s);
			if (q < 4 * s->period)
				write_silence(s, 4 * s->period - q);
		} else if (s->played) {
			DBG("hold over: stop");
			drop_alsa(s);
			snd_pcm_drop(s->pcm);
			snd_pcm_prepare(s->pcm);
			s->played = 0;
		}
	} else if (s->pend_n) {
		if (st != SND_PCM_STATE_RUNNING && !s->leadin && t - s->stopped_at > 1.0) {
			s->leadin = (snd_pcm_uframes_t)(leadin_s * s->ss.rate);
			DBG("lead-in %lu frames", (unsigned long)s->leadin);
		}
		if (s->leadin)
			s->leadin -= write_silence(s, s->leadin);
		if (!s->leadin)
			write_pending(s);
	}
	st = snd_pcm_state(s->pcm);
	if (st == SND_PCM_STATE_RUNNING) {
		s->stopped_at = 0;
		if (!s->was_running) {
			s->was_running = 1;
			DBG("started");
			if (s->started_cb)
				stream_notify(s, s->started_cb, s->started_ud, -1);
		}
	} else {
		if (!s->stopped_at)
			s->stopped_at = t;
		s->was_running = 0;
	}
	now = time(NULL);
	if (now != s->last_report) {
		status_write(s, st == SND_PCM_STATE_RUNNING && !s->corked);
		s->last_report = now;
	}
}

static snd_pcm_sframes_t queued_frames(pa_stream *s)
{
	return alsa_queued(s) + s->pend_n + s->leadin;
}

EXPORT size_t pa_stream_writable_size(const pa_stream *cs)
{
	pa_stream *s = (pa_stream *)cs;
	snd_pcm_sframes_t q;
	if (!s->pcm)
		return (size_t)-1;
	q = queued_frames(s);
	if ((snd_pcm_uframes_t)q >= s->buffer)
		return 0;
	return (s->buffer - q) * s->in_frame;
}

static inline int32_t conv(pa_stream *s, const uint8_t *p)
{
	int32_t v;
	switch (s->ss.format) {
	case PA_SAMPLE_S16LE:
		v = (int32_t)((uint32_t)p[0] << 16 | (uint32_t)p[1] << 24);
		break;
	case PA_SAMPLE_S24LE:
		v = (int32_t)((uint32_t)p[0] << 8 | (uint32_t)p[1] << 16 | (uint32_t)p[2] << 24);
		break;
	case PA_SAMPLE_S24_32LE: {
		uint32_t u;
		memcpy(&u, p, 4);
		v = (int32_t)(u << 8);
		break;
	}
	case PA_SAMPLE_S32LE:
		memcpy(&v, p, 4);
		break;
	default: {	/* FLOAT32LE: x * 2^31, exact for 24-bit content */
		float f;
		double d;
		memcpy(&f, p, 4);
		d = (double)f * 2147483648.0;
		if (d >= 2147483647.0) {
			v = INT32_MAX;
			if (d > 2147483648.0)
				tot.clipped++;
		} else if (d <= -2147483648.0) {
			v = INT32_MIN;
			if (d < -2147483648.0)
				tot.clipped++;
		} else {
			/* a gain or resampler leaves values off the grid,
			 * which the caller's check catches */
			v = (int32_t)nearbyint(d);
		}
		break;
	}
	}
	return v;
}

EXPORT int pa_stream_write(pa_stream *s, const void *data, size_t nbytes,
			   pa_free_cb_t free_cb, int64_t offset, pa_seek_mode_t seek)
{
	size_t frames = nbytes / s->in_frame;
	const uint8_t *p = data;
	(void)offset;
	if (seek != PA_SEEK_RELATIVE || offset)
		DBG("write seek %d offset %lld ignored", seek, (long long)offset);
	if (s->pend_n + frames > s->pend_cap) {
		s->pend_cap = (s->pend_n + frames) * 2;
		s->pend = realloc(s->pend, s->pend_cap * 8);
		s->pend_h = realloc(s->pend_h, s->pend_cap * 8);
		s->pend_z = realloc(s->pend_z, s->pend_cap);
		if (!s->pend || !s->pend_h || !s->pend_z)
			abort();
	}
	for (size_t f = 0; f < frames; f++) {
		uint64_t h = 0;
		uint8_t nz = 0;
		for (unsigned ch = 0; ch < 2; ch++) {
			size_t i = f * 2 + ch;
			int32_t v = conv(s, p + i * (s->in_frame / 2));
			/* the S/PDIF word: the top 24 bits */
			uint32_t w = (uint32_t)v >> 8;
			/* grid: a 24-bit source leaves the low 8 bits zero,
			 * 16-bit the low 16 */
			if (v & 0xff)
				tot.off24++;
			if (v & 0xffff)
				tot.off16++;
			if (w) {
				h += fmix32(w | ch << 24);
				nz++;
			}
			s->pend[s->pend_n * 2 + i] = v;
		}
		s->pend_h[s->pend_n + f] = h;
		s->pend_z[s->pend_n + f] = nz;
		tot.acc += h;
		tot.nz += nz;
	}
	tot.n += frames * 2;
	s->pend_n += frames;
	s->written += frames * s->in_frame;
	if (free_cb)
		free_cb((void *)data);
	stream_service(s);
	return 0;
}

static void j_stream_success(struct job *j)
{
	if (j->cb)
		((pa_stream_success_cb_t)j->cb)(j->obj, 1, j->ud);
	stream_unref_locked(j->obj);
}

static pa_operation *stream_op(pa_stream *s, pa_stream_success_cb_t cb, void *ud)
{
	pa_operation *o = op_new();
	s->ref++;
	enqueue(s->ctx->ml, j_stream_success, o, s, cb, ud, 0);
	return o;
}

EXPORT pa_operation *pa_stream_cork(pa_stream *s, int b, pa_stream_success_cb_t cb, void *ud)
{
	/* corked: what ALSA holds plays out, then silence holds the loopback
	 * (stream_service); pending frames wait for the uncork */
	DBG("cork %d", b);
	if (b && !s->corked)
		s->hold_until = mono() + hold_s;
	s->corked = !!b;
	stream_service(s);
	return stream_op(s, cb, ud);
}

EXPORT pa_operation *pa_stream_flush(pa_stream *s, pa_stream_success_cb_t cb, void *ud)
{
	DBG("flush");
	if (s->pcm) {
		drop_queued(s);
		snd_pcm_drop(s->pcm);
		snd_pcm_prepare(s->pcm);
	}
	s->pend_n = 0;
	s->leadin = 0;
	s->was_running = 0;
	return stream_op(s, cb, ud);
}

static void fill_timing(pa_stream *s)
{
	pa_timing_info *t = &s->ti;
	snd_pcm_sframes_t q = queued_frames(s);
	memset(t, 0, sizeof(*t));
	gettimeofday(&t->timestamp, NULL);
	t->synchronized_clocks = 1;
	t->playing = s->pcm && snd_pcm_state(s->pcm) == SND_PCM_STATE_RUNNING;
	t->write_index = s->written;
	t->read_index = s->written - (int64_t)q * s->in_frame;
	if (t->read_index < 0)
		t->read_index = 0;
	t->configured_sink_usec = 0;
	t->since_underrun = s->written;
}

EXPORT pa_operation *pa_stream_update_timing_info(pa_stream *s, pa_stream_success_cb_t cb, void *ud)
{
	fill_timing(s);
	return stream_op(s, cb, ud);
}

EXPORT const pa_timing_info *pa_stream_get_timing_info(pa_stream *s)
{
	fill_timing(s);
	return &s->ti;
}
