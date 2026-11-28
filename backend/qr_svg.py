"""Minimal pure-Python ISO/IEC 18004 QR Code SVG generator (Byte mode, ECC Level L, Versions 1-4)."""

from html import escape

_EXP = [0] * 512
_LOG = [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _x
    _EXP[_i + 255] = _x
    _LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
del _i, _x

# (version, total_size, data_codewords, ecc_codewords, alignment_centers)
_VERSIONS = [
    (1, 21, 19, 7, ()),
    (2, 25, 34, 10, (18,)),
    (3, 29, 55, 15, (22,)),
    (4, 33, 80, 20, (26,)),
]

# Precomputed 15-bit format strings for ECC level L (01) and masks 0..7
_FORMAT_BITS_L = [
    0x77C4, 0x72F3, 0x7DAA, 0x789D,
    0x662F, 0x6318, 0x6C41, 0x6976,
]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _EXP[_LOG[a] + _LOG[b]]


def _rs_generator(degree: int) -> list[int]:
    poly = [1]
    for i in range(degree):
        factor = [1, _EXP[i]]
        next_poly = [0] * (len(poly) + 1)
        for j, p_coef in enumerate(poly):
            for k, f_coef in enumerate(factor):
                next_poly[j + k] ^= _gf_mul(p_coef, f_coef)
        poly = next_poly
    return poly


def _rs_remainder(data: list[int], ecc_len: int) -> list[int]:
    gen = _rs_generator(ecc_len)
    buf = list(data) + [0] * ecc_len
    for i in range(len(data)):
        coef = buf[i]
        if coef != 0:
            for j in range(len(gen)):
                buf[i + j] ^= _gf_mul(gen[j], coef)
    return buf[len(data):]


def _encode_bytes(payload: bytes):
    length = len(payload)
    for version, size, data_cap, ecc_len, aligns in _VERSIONS:
        # 4-bit mode (0100) + 8-bit count + 8*length bits + 4-bit terminator
        if length + 2 <= data_cap:
            bits: list[int] = []

            def push(val: int, width: int):
                for shift in range(width - 1, -1, -1):
                    bits.append((val >> shift) & 1)

            push(0b0100, 4)
            push(length, 8)
            for b in payload:
                push(b, 8)

            max_bits = data_cap * 8
            term = min(4, max_bits - len(bits))
            push(0, term)
            while len(bits) % 8 != 0:
                bits.append(0)

            pad_bytes = (0xEC, 0x11)
            pad_idx = 0
            while len(bits) < max_bits:
                push(pad_bytes[pad_idx % 2], 8)
                pad_idx += 1

            codewords = [
                sum(bits[i + b] << (7 - b) for b in range(8))
                for i in range(0, len(bits), 8)
            ]
            ecc = _rs_remainder(codewords, ecc_len)
            return version, size, aligns, codewords + ecc
    raise ValueError("QR payload too long (max 78 UTF-8 bytes)")


def _place_finder(grid, reserved, r0: int, c0: int):
    size = len(grid)
    for dr in range(-1, 8):
        for dc in range(-1, 8):
            r, c = r0 + dr, c0 + dc
            if not (0 <= r < size and 0 <= c < size):
                continue
            reserved[r][c] = True
            if 0 <= dr <= 6 and 0 <= dc <= 6:
                is_dark = (
                    dr in (0, 6)
                    or dc in (0, 6)
                    or (2 <= dr <= 4 and 2 <= dc <= 4)
                )
                grid[r][c] = 1 if is_dark else 0
            else:
                grid[r][c] = 0


def _place_alignment(grid, reserved, r0: int, c0: int):
    for dr in range(-2, 3):
        for dc in range(-2, 3):
            r, c = r0 + dr, c0 + dc
            reserved[r][c] = True
            is_dark = abs(dr) == 2 or abs(dc) == 2 or (dr == 0 and dc == 0)
            grid[r][c] = 1 if is_dark else 0


def _reserve_format(reserved, size: int):
    for i in range(9):
        if i != 6:
            reserved[8][i] = True
            reserved[i][8] = True
    for i in range(8):
        reserved[8][size - 1 - i] = True
    for i in range(7):
        reserved[size - 1 - i][8] = True


def _apply_format(grid, size: int, mask_id: int):
    fmt = _FORMAT_BITS_L[mask_id]
    for i in range(6):
        bit = (fmt >> i) & 1
        grid[8][size - 1 - i] = (fmt >> i) & 1 if False else bit
    # Standard format bit coordinates
    coords_a = [
        (8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 7), (8, 8),
        (7, 8), (5, 8), (4, 8), (3, 8), (2, 8), (1, 8), (0, 8),
    ]
    coords_b = [
        (size - 1, 8), (size - 2, 8), (size - 3, 8), (size - 4, 8),
        (size - 5, 8), (size - 6, 8), (size - 7, 8),
        (8, size - 8), (8, size - 7), (8, size - 6), (8, size - 5),
        (8, size - 4), (8, size - 3), (8, size - 2), (8, size - 1),
    ]
    for idx in range(15):
        bit = (fmt >> (14 - idx)) & 1
        r1, c1 = coords_a[idx]
        r2, c2 = coords_b[idx]
        grid[r1][c1] = bit
        grid[r2][c2] = bit


def _mask_fn(mask_id: int, r: int, c: int) -> bool:
    if mask_id == 0:
        return (r + c) % 2 == 0
    if mask_id == 1:
        return r % 2 == 0
    if mask_id == 2:
        return c % 3 == 0
    if mask_id == 3:
        return (r + c) % 3 == 0
    if mask_id == 4:
        return (r // 2 + c // 3) % 2 == 0
    if mask_id == 5:
        return (r * c) % 2 + (r * c) % 3 == 0
    if mask_id == 6:
        return ((r * c) % 2 + (r * c) % 3) % 2 == 0
    return ((r + c) % 2 + (r * c) % 3) % 2 == 0


def _penalty(grid) -> int:
    size = len(grid)
    score = 0
    for r in range(size):
        run = 1
        for c in range(1, size):
            if grid[r][c] == grid[r][c - 1]:
                run += 1
            else:
                if run >= 5:
                    score += 3 + (run - 5)
                run = 1
        if run >= 5:
            score += 3 + (run - 5)
    for c in range(size):
        run = 1
        for r in range(1, size):
            if grid[r][c] == grid[r - 1][c]:
                run += 1
            else:
                if run >= 5:
                    score += 3 + (run - 5)
                run = 1
        if run >= 5:
            score += 3 + (run - 5)
    for r in range(size - 1):
        for c in range(size - 1):
            v = grid[r][c]
            if v == grid[r][c + 1] == grid[r + 1][c] == grid[r + 1][c + 1]:
                score += 3
    return score


def build_qr_matrix(text: str) -> list[list[int]]:
    payload = text.encode("utf-8")
    _version, size, aligns, all_bytes = _encode_bytes(payload)

    base = [[0] * size for _ in range(size)]
    reserved = [[False] * size for _ in range(size)]

    _place_finder(base, reserved, 0, 0)
    _place_finder(base, reserved, 0, size - 7)
    _place_finder(base, reserved, size - 7, 0)

    for i in range(8, size - 8):
        reserved[6][i] = True
        reserved[i][6] = True
        bit = 1 if i % 2 == 0 else 0
        base[6][i] = bit
        base[i][6] = bit

    for center in aligns:
        _place_alignment(base, reserved, center, center)

    # Dark module
    reserved[size - 8][8] = True
    base[size - 8][8] = 1
    _reserve_format(reserved, size)

    # Place data bits in zigzag columns
    bits = [(b >> shift) & 1 for b in all_bytes for shift in range(7, -1, -1)]
    bit_idx = 0
    col = size - 1
    upward = True
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if upward else range(size)
        for r in rows:
            for dc in (0, -1):
                c = col + dc
                if not reserved[r][c]:
                    base[r][c] = bits[bit_idx] if bit_idx < len(bits) else 0
                    bit_idx += 1
        col -= 2
        upward = not upward

    best_grid = None
    best_score = None
    for mask_id in range(8):
        candidate = [row[:] for row in base]
        for r in range(size):
            for c in range(size):
                if not reserved[r][c] and _mask_fn(mask_id, r, c):
                    candidate[r][c] ^= 1
        _apply_format(candidate, size, mask_id)
        score = _penalty(candidate)
        if best_score is None or score < best_score:
            best_score = score
            best_grid = candidate

    return best_grid


def render_qr_svg(text: str, module_px: int = 8, quiet: int = 2) -> str:
    matrix = build_qr_matrix(text)
    n = len(matrix)
    total = n + quiet * 2
    rects = []
    for r, row in enumerate(matrix):
        for c, val in enumerate(row):
            if val:
                rects.append(f'<rect x="{c + quiet}" y="{r + quiet}" width="1" height="1"/>')
    px = total * module_px
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total} {total}" '
        f'width="{px}" height="{px}" role="img" aria-label="{escape(text)}">'
        f'<rect width="{total}" height="{total}" fill="#ffffff"/>'
        f'<g fill="#173c2c">{"".join(rects)}</g>'
        f"</svg>"
    )
