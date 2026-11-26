# Read Pure Omega (`.om`) in 60 Seconds — Developer Rosetta Card

Never read Omega before? If you know **C, Rust, or Python**, you already know 95% of `omega-seats`. Pure seeded Omega (`om2`) was designed to have **one tiny, inspectable grammar** with zero hidden runtime, zero macros, zero preprocessor, zero garbage collector, and zero implicit casts.

---

## The 6 Rules That Explain Every Single File in `src/`

1. **Prefix operators, no punctuation:** Write `add a b` instead of `a + b`, `lt i n` instead of `i < n`, and `foo a b` instead of `foo(a, b)`. Every keyword takes a fixed number of arguments, so commas and semicolons don't exist.
2. **One statement per line, `end` closes blocks:** `if`, `else`, `while`, `for`, `fn` all close with `end`. Comments start with `note`.
3. **Explicit types on literals & casts (zero implicit coercions):** `i = ulong 0` creates a 64-bit unsigned `i`. Converting `ulong` -> `uchar` traps (`exit 105`) if the value exceeds 255, so masking is explicit: `uchar and v ulong 255`.
4. **Every loop is bounded (`bound N`):** `while lt i n bound 4096` traps (`exit 104`) if a bug ever tries to spin past 4096 iterations. No accidental infinite hangs in protocol parsers.
5. **No `malloc` / no `free` / no pointers:** Memory lives in statically sized `global` arrays or local stack arrays (`buf = new uchar 64 0`) with automatic runtime bounds checks (`exit 103` on out-of-bounds). Every index is checked; buffer overflows are impossible.
6. **Direct Linux syscalls as typed host words:** `socknew`, `bind`, `listen`, `accept`, `pollfds`, `peercred`, `sendmsg`, `recv`, `fopen`, `pread`, `pwrite`, `fork`, `execenv`, `random` compile straight into AArch64 / x86-64 machine instructions — **zero `libc`**.

---

## Side-by-Side Rosetta Table

| Concept | C / Rust / Python | Pure Seeded Omega (`om2`) |
|---|---|---|
| Comment | `// check bounds` or `# check bounds` | `note check bounds` |
| Function | `bool is_ws(uint8_t c)` | `fn is_ws c uchar to bool` ... `end` |
| Variable init | `uint64_t i = 0;` | `i = ulong 0` |
| Arithmetic | `a + b * 4` | `add a mul b ulong 4` |
| Bitwise / Shift | `(v >> 8) & 255` | `and shr v ulong 8 ulong 255` |
| Comparison | `if (x >= w) { x = w - 1; }` | `if ge x w` / `x = sub w ulong 1` / `end` |
| Array read/write | `b = buf[i]; buf[i] = 0;` | `b = get buf i` / `put buf i uchar 0` |
| Bounded loop | `while (i < n) { i++; }` | `while lt i n bound 4096` / `i = add i ulong 1` / `end` |
| Fixed loop | `for (int i = 0; i < 16; i++)` | `for i ulong 16` ... `end` |
| Slice parameter | `const uint8_t *s, size_t len` | `s view uchar *` (length is `len s`) |
| Return | `return true;` | `ret true` |
| Local stack array | `uint8_t dig[24] = {0};` | `dig = new uchar 24 0` |
| Global static array | `static uint8_t buf[8192];` | `global buf uchar 8192` |
| String literal | `static const char t[] = "IHDR";` | `text t "IHDR"` |
| Syscall `getrandom` | `getrandom(raw, 16, 0)` | `kr = random raw ulong 0 ulong 16 int 0` |

---

## Real Code Walkthrough: 14 Lines from `src/png.om`

Here is the real IEEE 802.3 CRC-32 table builder in `omega-seats`:

```omega
note Pure Omega (src/png.om)                  | Equivalent C
----------------------------------------------|-----------------------------------------
fn png_init_crc to void                       | void png_init_crc(void) {
  if eq get png_crc_ready 0 ulong 1           |   if (png_crc_ready[0] == 1)
    ret                                       |     return;
  end                                         |
  i = ulong 0                                 |   uint64_t i = 0;
  while lt i ulong 256 bound 256              |   while (i < 256) {
    c = uint i                                |     uint32_t c = (uint32_t)i;
    b = ulong 0                               |     uint64_t b = 0;
    while lt b ulong 8 bound 8                |     while (b < 8) {
      if ne and c uint 1 uint 0               |       if ((c & 1u) != 0)
        c = xor shr c uint 1 uint 0xedb88320  |         c = (c >> 1) ^ 0xedb88320u;
      else                                    |       else
        c = shr c uint 1                      |         c = c >> 1;
      end                                     |
      b = add b ulong 1                       |       b++;
    end                                       |     }
    put png_crc_tbl i c                       |     png_crc_tbl[i] = c;
    i = add i ulong 1                         |     i++;
  end                                         |   }
  put png_crc_ready 0 ulong 1                 |   png_crc_ready[0] = 1;
end                                           | }
```

---

## Real Code Walkthrough: Wayland Pointer Injection (`src/wayland_comp.om`)

```omega
note Inject pointer motion ONLY into clients bound to `seat`
fn wl_seat_inject_move seat ulong x ulong y ulong to void
  put s_ptr_x seat x                note update this seat's virtual pointer X
  put s_ptr_y seat y                note update this seat's virtual pointer Y
  for c ulong 32                    note scan client slots 0..31
    if ne get wc_active c ulong 0   note if client slot is connected...
      if eq get wc_seat c seat      note ...and belongs strictly to THIS seat:
        pid = get wc_ptr_id c       note   get client's wl_pointer object ID
        if ne pid uint 0
          fd = get wc_fd c
          wlm_begin ulong pid ulong 2     note wl_pointer.motion (event opcode 2)
          wlm_u32 wl_now_ms               note timestamp (ms)
          wlm_u32 shl x ulong 8           note Wayland 24.8 fixed-point X
          wlm_u32 shl y ulong 8           note Wayland 24.8 fixed-point Y
          ok1 = wlm_send fd               note sendmsg(MSG_NOSIGNAL) — no SIGPIPE
          wlm_begin ulong pid ulong 5     note wl_pointer.frame (event opcode 5)
          ok2 = wlm_send fd
        end
      end
    end
  end
end
```

---

## Two Quirks to Know When Editing `.om`

1. **No short-circuit `and`/`or`:** `and` and `or` evaluate *both* sides. Always guard an array bounds check in an outer `if` before calling `get arr idx`.
2. **Globals are never function arguments (`error 19`):** Functions read and write `global` arrays directly by name instead of passing them as parameters. And every function has a 16-register ceiling (`error 12`) and 6 parameter slots (`error 9`), which naturally encourages small, readable helper functions!

## How Compilation Works

`omc` reads concatenated `.om` files on `stdin` and writes a complete standalone static executable on `stdout` — no linker, no `crt0.o`, no `libc`, no build-system mystery:

```sh
{ printf 'om2\n'; cat src/cli_main.om; } | ~/canon/omega-mv/seed/out/omc > bin/omega-seats
chmod +x bin/omega-seats
```

Exit `0` means compiled cleanly; exit `1..30` prints `omc: line N: error K`. That's the entire toolchain.
