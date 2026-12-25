/* Analysis addresses: this does not prove that the RAM is free. Everything lies inside
 * the range upstream's own TIGA demo uses (0x220E0000-0x22190AD8). */
OUTPUT_FORMAT("elf32-littlearm")
OUTPUT_ARCH(arm)
ENTRY(np_hook)
PHDRS { code PT_LOAD FLAGS(5); state PT_LOAD FLAGS(6); }
SECTIONS {
  .state 0x220EE000 (NOLOAD) : {
    KEEP(*(.np_mailbox)) . = 0x40; KEEP(*(.np_status)) . = 0x80; *(.bss*) *(COMMON) . = 0x100;
  } :state
  /* The stock veneer loads 0xE76D, then 0x1001 for the upper half. With the same lower half
   * here, changing that one instruction redirects it: one aligned 4-byte write. */
  .text 0x220EE76C : { KEEP(*(.text.np_hook)) *(.text*) *(.rodata*) } :code
  .fb 0x220EF000 (NOLOAD) : { KEEP(*(.np_fb)) } :state
  .data : { *(.data*) } :state
  /DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) *(.note*) }
}
ASSERT(SIZEOF(.text) <= 0x894, "Code runs into the pictures")
ASSERT(SIZEOF(.state) == 0x100, "State outgrew its 256 bytes")
ASSERT(SIZEOF(.data) == 0, "Initialized data is not uploaded")
INCLUDE sdk/fr8000_syscalls.ld
