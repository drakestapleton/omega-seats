# Tier 3: Native Aienux Multi-Seat Specification (`SLAB` Framebuffer + Private Input Ring + Semantic UI Tree)

**Status:** `SPECIFIED + HOST_EXERCISED` (executable pure-Omega kernel-model reference units in `aienux/*.om` pass all positive and negative controls in `bin/gate-core`; bare-metal Aienux kernel integration is `NOT_RUN` pending FR-8 bare-metal kernel primitives in `omega-mv`).

---

## 1. Motivation: Why Aienux Needs Neither Wayland Sockets Nor WindowServer Locks

Both X11 and Wayland inherit decades of Unix single-user desktop assumptions (socket serialization, `SCM_RIGHTS` fd shuffling, global clipboard/keymap conventions, pixel-first OCR scraping for agents). On **Aienux** (`omega-mv/aienux/`), virtual agent seats are **first-class capability-gated OS primitives**:

1. **Zero-Copy `SLAB` Framebuffers (`aienux/seat_slab.om`)** — No socket blitting, no `SCM_RIGHTS`.
2. **Lock-Free Private SPSC Input Rings (`aienux/seat_ring.om`)** — Each seat has its own hardware-isolated ring; cross-seat snooping is structurally impossible.
3. **Zero-Pixel Semantic UI Tree (`aienux/seat_uitree.om`)** — Agents inspect and press typed UI elements directly without burning vision tokens on pixel OCR, while `SENSITIVE` credential fields are kernel-redacted.

---

## 2. Capability Authority Invariant (Aligned with `omega-mv/aienux/capability/`)

Every seat `S in [0, 16)` is bound to a **64-bit generation capability** `(cap_id: u64, cap_gen: u64)` (`cap_gen > 0`):
- **I-CAP-1 (Generation Match):** Every framebuffer commit, input ring enqueue/dequeue, and UI tree dispatch MUST supply the seat's live `cap_gen`. Any mismatch returns a typed refusal (`ASLAB_ERR_STALE_CAP`, `ARING_ERR_CAP`, `UIT_ERR_CAP`) with zero state mutation.
- **I-CAP-2 (Monotonic Revocation):** Rotating `cap_gen` to `new_gen > old_gen` (`aslab_rotate_gen`) immediately invalidates all prior leases held by revoked or timed-out agents; rollback (`new_gen <= old_gen`) is refused.

---

## 3. Component 1: `SLAB` Framebuffer Descriptor (`aienux/seat_slab.om`)

Each seat owns a page-aligned contiguous physical memory slab (`64 MiB` stride per seat in the model; `ARGB8888` `stride = width * 4`):

| Field | Type | Invariant |
|---|---|---|
| `aslab_cap_id`, `aslab_cap_gen` | `ulong` | Live capability identity + monotonic generation (`> 0`) |
| `aslab_w`, `aslab_h`, `aslab_stride` | `ulong` | `64 <= w <= 7680`, `64 <= h <= 4320`, `stride == w * 4` |
| `aslab_flags` | `ulong` | **Strict `W^X`**: ONLY `ASLAB_RW_NX (1)` accepted; `ASLAB_RWX (7)` refused with `ASLAB_ERR_WX_VIOLATION` |
| `aslab_dx0..aslab_dy1`, `aslab_dirty` | `ulong` | Bounding-box dirty-rectangle union across `aslab_commit_rect` calls; out-of-bounds or zero-area rects refused (`ASLAB_ERR_BOUNDS`) |
| `aslab_seq` | `ulong` | Monotonic frame commit counter (incremented only on valid authorized commits) |

ABI note: `aslab_commit_rect(seat, cap_id, cap_gen, xy, wh)` packs 32-bit coordinates `(rx << 32 | ry)` and `(rw << 32 | rh)` in two 64-bit registers to fit AArch64's 6-register call ABI with zero stack spills.

---

## 4. Component 2: Lock-Free SPSC Private Input Ring (`aienux/seat_ring.om`)

Each seat owns a dedicated 64-entry Single-Producer / Single-Consumer ring buffer (`ARING_CAP = 64`, `ARING_MASK = 63`):

- **Event Kinds:** `AEV_PTR_MOVE (1)`, `AEV_PTR_BTN (2)`, `AEV_KEY (3)`, `AEV_FOCUS (4)`, `AEV_SEMANTIC (5)`.
- **I-RING-1 (Seat Isolation):** Pushing or popping on Seat `A` with Seat `B`'s `cap_gen` returns `ARING_ERR_CAP`; Seat `B`'s `head`, `tail`, and event slots are completely untouched.
- **I-RING-2 (Explicit Backpressure):** When `tail - head >= 64`, `aring_push` returns `ARING_ERR_FULL` and never overwrites unread events.
- **I-RING-3 (Strict FIFO):** `aring_pop` returns events in exact enqueue order and returns `ARING_ERR_EMPTY` when `head == tail`.

---

## 5. Component 3: Zero-Pixel Semantic UI Tree (`aienux/seat_uitree.om`)

Each seat hosts a typed accessibility/semantic widget graph (`UIT_NODES_PER_SEAT = 32` per seat in the host model; expandable under Aienux's kernel arena):

- **Roles:** `UIT_ROLE_WINDOW (1)`, `UIT_ROLE_BUTTON (2)`, `UIT_ROLE_TEXTBOX (3)`, `UIT_ROLE_LINK (4)`.
- **Flags:** `VISIBLE (1)`, `ENABLED (2)`, `FOCUSED (4)`, `SENSITIVE (8)`.
- **Actions:** `UIT_ACT_PRESS (1)`, `UIT_ACT_FOCUS (2)`, `UIT_ACT_READ (3)`.
- **I-UIT-1 (Topmost Hit-Testing):** `uit_hit_test(seat, px, py)` scans from topmost node down (`cnt-1 .. 0`), returning the first node with `(flags & (VISIBLE|ENABLED)) == 3` containing `(px, py)` strictly inside `seat`.
- **I-UIT-2 (Disabled Guard):** Dispatching an action against any node without `ENABLED` returns `UIT_ERR_DISABLED`.
- **I-UIT-3 (Credential Redaction):** Dispatching `UIT_ACT_READ` on a node marked `UIT_FLG_SENSITIVE` (password, OTP, private key) ALWAYS fails closed with `UIT_ERR_SENSITIVE` — protecting secrets from accidental agent prompt exfiltration.

---

## 6. Executable Verification Mapping (`tests/gate_core.om`)

All invariants above are exercised on every `make spark-test` run:
- `test_aienux_slab` — verifies `ASLAB_RWX` refusal, out-of-bounds rect refusal, dirty-rect union (`[10,20,30,40] U [25,5,50,15] == [10,5,75,60]`), and generation rotation invalidating old `cap_gen=1`.
- `test_aienux_ring` — verifies cross-seat cap mismatch refusal, empty-pop refusal, 64-slot fill + 65th `ARING_ERR_FULL` refusal, zero leakage into Seat 1, and exact FIFO pop order.
- `test_aienux_uitree` — verifies topmost button hit over enclosing window, wrong `cap_gen` refusal, press invoke increment, disabled button refusal, and `SENSITIVE` textbox readback redaction.
