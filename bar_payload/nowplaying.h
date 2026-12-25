/* GPL-2.0. Live progress bar for the TIGA LCD: the contract between PC and keyboard.
 * The PC writes np_mailbox and the picture that is not on screen; the payload draws. */
#ifndef NOWPLAYING_H
#define NOWPLAYING_H
#include "fr_types.h"

#define NP_W         320
#define NP_H         172
#define NP_MAGIC     0x50474954u  /* "TIGP" */
#define NP_ACTIVE    1u           /* the payload owns the screen */
#define NP_PLAYING   2u           /* the position moves */
#define NP_BACK      4u           /* after waking, open the message's page again */
#define NP_STALE_MS  30000u       /* no news for this long: the payload removes itself */
#define NP_MAX_STEP  5000u        /* a longer gap between ticks is the ROM clock wrapping */

/* The PC sends this as ONE write. seq_a == seq_b proves the copy is not half old, half new. */
typedef struct {
    u32 seq_a;                    /* new value for every message, never 0 */
    u32 magic;
    u32 flags;
    u32 position_ms;
    u32 duration_ms;              /* 0: unknown, the bar stays empty */
    u32 art_seq;                  /* picture np_fb[art_seq & 1]; 0: none yet */
    u16 bar_x, bar_y, bar_w, bar_h;
    u16 fill, track;              /* RGB565 */
    u32 art_sum;                  /* np_sum over the picture without the pixels of the bar */
    u32 page;                     /* the payload draws only while the stock GUI is on this page */
    u32 seq_b;
} np_mailbox_t;

/* The payload writes this, the PC may read it. */
typedef struct {
    u32 magic;
    u32 ticks;
    u32 seq;                      /* last accepted message */
    u32 art_seq;                  /* picture on screen; the other buffer is free to write */
    u32 frames;                   /* pictures pushed to the LCD */
    u32 owner;                    /* 1: this payload draws, the stock GUI is skipped */
    u32 bad;                      /* message whose picture did not match art_sum; it is not shown */
    u32 page;                     /* page of the stock GUI */
} np_status_t;

extern volatile np_mailbox_t np_mailbox;
extern volatile np_status_t np_status;
extern u16 np_fb[2][NP_W * NP_H];

#define NP_SUM_START   2166136261u /* FNV-1a over 16-bit pixels */
#define np_sum(s, px)  (((s) ^ (px)) * 16777619u)

enum { NP_STOCK, NP_OWN, NP_LEAVE };
int np_tick(void);               /* NP_LEAVE: the caller must take the payload out */

/* Supplied by port_tiga.c on the keyboard and by the test on the PC. */
u32  np_millis(void);
int  np_lcd_idle(void);
int  np_asleep(void);
u32  np_page(void);
u32  np_page_before(void);
void np_open_page(u32 page);
int  np_input(void);
void np_draw(const u16 *fb);
#endif
