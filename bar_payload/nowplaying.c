/* GPL-2.0. The progress bar itself. Plain C without addresses, so the PC can run it too. */
#include "nowplaying.h"

volatile np_mailbox_t np_mailbox __attribute__((section(".np_mailbox")));
volatile np_status_t np_status __attribute__((section(".np_status")));
u16 np_fb[2][NP_W * NP_H] __attribute__((section(".np_fb")));

_Static_assert(sizeof(np_mailbox_t) == 48, "tools/tiga_lab/nowplaying.py packs 48 bytes");

static np_mailbox_t cur;          /* last accepted message */
static u32 last_ms, since_ms;     /* clock at the last tick; time since that message */
static u32 drawn;                 /* filled pixels on screen */
static u32 checked, row, sum;     /* last picture that matched its sum; progress of the check */
static u8 dirty;

static int valid(const np_mailbox_t *m)
{
    if (m->magic != NP_MAGIC || !m->seq_a || m->seq_a != m->seq_b) return 0;
    if (!(m->flags & NP_ACTIVE)) return 1;
    /* The bar is written into np_fb: never outside it. */
    return m->art_seq && m->bar_w && m->bar_h &&
           m->bar_x + m->bar_w <= NP_W && m->bar_y + m->bar_h <= NP_H;
}

static u32 filled(void)
{
    u32 pos = cur.position_ms, dur = cur.duration_ms, run = since_ms;
    if (!dur) return 0;
    if (pos > dur) pos = dur;
    if (!(cur.flags & NP_PLAYING)) run = 0;
    pos = run < dur - pos ? pos + run : dur;
    while (dur > 0xFFFFFFFFu / NP_W) { dur >>= 1; pos >>= 1; }  /* keeps pos * width in 32 bits */
    return pos * cur.bar_w / dur;
}

/* One row per call, so the main loop never waits for a whole picture. */
static int art_ok(void)
{
    const u16 *p;
    u32 x;
    if (checked == cur.art_seq) return 1;
    if (row < NP_H) {
        p = np_fb[cur.art_seq & 1] + row * NP_W;
        for (x = 0; x < NP_W; x++)
            if (row < cur.bar_y || row >= (u32)cur.bar_y + cur.bar_h || x < cur.bar_x || x >= (u32)cur.bar_x + cur.bar_w)
                sum = np_sum(sum, p[x]);
        if (++row < NP_H) return 0;
        if (sum == cur.art_sum) checked = cur.art_seq;
        else np_status.bad = cur.seq_a;
    }
    return checked == cur.art_seq;
}

int np_tick(void)
{
    np_mailbox_t m;
    u32 now = np_millis(), step = now - last_ms, want, x, y;
    u16 *fb;

    m.seq_a = np_mailbox.seq_a;   /* first */
    m.magic = np_mailbox.magic;
    m.flags = np_mailbox.flags;
    m.position_ms = np_mailbox.position_ms;
    m.duration_ms = np_mailbox.duration_ms;
    m.art_seq = np_mailbox.art_seq;
    m.bar_x = np_mailbox.bar_x;
    m.bar_y = np_mailbox.bar_y;
    m.bar_w = np_mailbox.bar_w;
    m.bar_h = np_mailbox.bar_h;
    m.fill = np_mailbox.fill;
    m.track = np_mailbox.track;
    m.art_sum = np_mailbox.art_sum;
    m.page = np_mailbox.page;
    m.seq_b = np_mailbox.seq_b;   /* last */

    last_ms = now;
    if (step <= NP_MAX_STEP && since_ms <= NP_STALE_MS) since_ms += step;
    np_status.magic = NP_MAGIC;
    np_status.ticks++;
    np_status.page = np_page();

    if (m.seq_a != cur.seq_a && valid(&m)) {
        cur = m;
        since_ms = 0;
        dirty = 1;
        row = 0;
        sum = NP_SUM_START;
        np_status.seq = m.seq_a;
    }
    /* PSRAM may lose this code some seconds after the display falls asleep: leave before that. */
    if (np_asleep() || !(cur.flags & NP_ACTIVE) || since_ms > NP_STALE_MS) {
        np_status.owner = 0;
        return NP_LEAVE;
    }
    /* Waking shows page 0 for a moment and then page 1. Any page the user picks leaves another page before it. */
    if (np_status.page == 1 && !np_page_before() && (cur.flags & NP_BACK)) {
        np_open_page(cur.page);
        np_status.page = np_page();
    }
    /* Only the stock GUI task handles the knob, so it runs until it has taken the input. */
    if (np_status.page != cur.page || np_input()) {
        dirty = 1;                /* draw everything again afterwards */
        return np_status.owner = NP_STOCK;
    }
    if (!art_ok()) return np_status.owner;       /* the picture before it stays meanwhile */
    want = filled();
    if (!dirty && want == drawn) return np_status.owner;
    if (!np_lcd_idle()) return np_status.owner;  /* the LCD still reads a picture: next tick */

    fb = np_fb[cur.art_seq & 1];
    for (y = cur.bar_y; y < (u32)cur.bar_y + cur.bar_h; y++)
        for (x = 0; x < cur.bar_w; x++)
            fb[y * NP_W + cur.bar_x + x] = x < want ? cur.fill : cur.track;
    np_draw(fb);
    drawn = want;
    dirty = 0;
    np_status.art_seq = cur.art_seq;
    np_status.frames++;
    return np_status.owner = NP_OWN;
}
