/* GPL-2.0. The only file that knows firmware addresses. board.h belongs to another firmware build, so
 * these were read from this unit (docs/LAB_NOTES.md, sessions 7 and 8). */
#include "timer.h"
#include "nowplaying.h"

/* Where the main loop's veneer at 0x1100108C goes in the stock firmware. */
#define FW_GUI_FN ((void (*)(void))0x1001E76Du)
/* Waits for the panel's refresh signal, then sends 320 x 172 pixels by DMA. */
#define DRAW_FN    ((void (*)(const u8 *))0x10019EB1u)
#define LCD_IDLE   (*(volatile u8 *)0x11003968u)   /* set to 1 by the DMA-done interrupt */
/* The stock GUI task checks both before it draws. The refresh wait would block on a sleeping panel. */
#define GUI_ASLEEP   (*(volatile u8 *)0x110038BEu)
#define PANEL_ASLEEP (*(volatile u8 *)0x110038CBu)
#define GUI_PAGE     (*(volatile u8 *)0x110038BAu)
#define GUI_PAGE_BEFORE (*(volatile u8 *)0x110038BBu)
/* The stock GUI's own way to change the page: it writes those two and the byte after them (session 8). */
#define OPEN_PAGE_FN ((void (*)(u32))0x10009BA1u)
/* The stock GUI task hands this byte to the page's code and clears it (0x1001E3AC): the knob, written by 0x1001E00C (session 10). */
#define GUI_INPUT    (*(volatile u8 *)0x110038B7u)
/* The upper half of the veneer's target: movt ip,#0x1001 in the stock firmware. */
#define JUMP          (*(volatile u32 *)0x11001090u)
#define JUMP_ORIGINAL 0x0C01F2C1u

/* The loop calls this instead of the stock GUI task: same C calling convention, so nothing
 * has to be saved. Its address ends in 0xE76C on purpose (nowplaying.ld). */
void np_hook(void)
{
    int r = np_tick();
    if (r == NP_LEAVE) {
        JUMP = JUMP_ORIGINAL;     /* the last thing this payload does until the PC installs it again */
        __asm volatile ("dsb\n isb");
    }
    if (r != NP_OWN) FW_GUI_FN();
}

u32  np_millis(void)          { return fr_millis(); }
int  np_lcd_idle(void)        { return LCD_IDLE; }
int  np_asleep(void)          { return GUI_ASLEEP || PANEL_ASLEEP; }
u32  np_page(void)            { return GUI_PAGE; }
u32  np_page_before(void)     { return GUI_PAGE_BEFORE; }
void np_open_page(u32 page)   { OPEN_PAGE_FN(page); }
int  np_input(void)           { return GUI_INPUT; }
void np_draw(const u16 *fb)   { DRAW_FN((const u8 *)fb); }
