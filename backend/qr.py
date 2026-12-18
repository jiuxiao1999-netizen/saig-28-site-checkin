"""QR Code Model 2, byte mode, error correction M, versions 1–6."""
from io import BytesIO
from itertools import groupby

from PIL import Image

# Number of equally-sized blocks, payload bytes per block, parity bytes per block.
BLOCKS = [(1,16,10), (1,28,16), (1,44,26), (2,32,18), (2,43,24), (4,27,16)]


def multiply(x, y):
    result = 0
    while y:
        if y & 1:
            result ^= x
        y >>= 1
        x = (x << 1) ^ (0x11D if x & 0x80 else 0)
    return result


def parity(data, count):
    poly, root = [1], 1
    for _ in range(count):
        poly = [a ^ multiply(b, root) for a, b in zip(poly+[0], [0]+poly)]
        root = multiply(root, 2)
    rest = [0] * count
    for byte in data:
        head = byte ^ rest[0]
        rest = [x ^ multiply(head, c) for x, c in zip(rest[1:]+[0], poly[1:])]
    return rest


def encode(data):
    for version, (count, size, ecc) in enumerate(BLOCKS, 1):
        if len(data) <= count*size - 2:
            break
    else:
        raise ValueError("二维码链接过长，请缩短访问地址")
    bits = "0100" + f"{len(data):08b}" + "".join(f"{x:08b}" for x in data) + "0000"
    words = [int(bits[i:i+8], 2) for i in range(0, len(bits), 8)]
    words.extend([0xEC, 0x11][i%2] for i in range(count*size-len(words)))
    rows = [words[i:i+size] for i in range(0, len(words), size)]
    checks = [parity(block, ecc) for block in rows]
    interleaved = [v for matrix in (rows, checks) for col in zip(*matrix) for v in col]
    return version, [int(x) for byte in interleaved for x in f"{byte:08b}"]


def format_info(matrix, mask):
    # M is 00. BCH(15,5), then XOR the fixed format mask.
    remainder = mask
    for _ in range(10):
        remainder = (remainder << 1) ^ (0x537 if remainder & 512 else 0)
    word = ((mask << 10) | remainder) ^ 0x5412
    n = len(matrix)
    first = [(8,y) for y in (0,1,2,3,4,5,7,8)] + [(x,8) for x in (7,5,4,3,2,1,0)]
    second = [(n-1-i,8) for i in range(8)] + [(8,n-7+i) for i in range(7)]
    for coords in [first,second]:
        for i,(x,y) in enumerate(coords):
            matrix[y][x] = (word >> i) & 1
    matrix[n-8][8] = 1


def base_matrix(version):
    n = 17 + version*4
    grid = [[None]*n for _ in range(n)]
    for i in range(n):
        grid[i][6] = grid[6][i] = 1-i%2
    for x,y in [(3,3), (3,n-4), (n-4,3)]:
        for dy in range(-4,5):
            for dx in range(-4,5):
                if 0 <= x+dx < n and 0 <= y+dy < n:
                    grid[y+dy][x+dx] = int(max(abs(dx),abs(dy)) not in (2,4))
    if version > 1:
        for dy in range(-2,3):
            for dx in range(-2,3):
                grid[n-7+dy][n-7+dx] = int(max(abs(dx),abs(dy)) != 1)
    format_info(grid, 0)
    return grid


def penalty(grid):
    score, n = 0, len(grid)
    for line in grid + list(zip(*grid)):
        bits = "".join(map(str, line))
        score += sum(size-2 for size in (len(list(run)) for _,run in groupby(line)) if size >= 5)
        score += 40*(bits.count("10111010000")+bits.count("00001011101"))
    for y in range(n-1):
        for x in range(n-1):
            if grid[y][x] == grid[y+1][x] == grid[y][x+1] == grid[y+1][x+1]:
                score += 3
    return score + 10*(abs(sum(map(sum, grid))*20-n*n*10)//(n*n))


def matrix(text):
    version, bits = encode(text.encode("utf-8"))
    base = base_matrix(version)
    n, x, up = len(base), len(base)-1, True
    positions = []
    while x > 0:
        if x == 6:
            x -= 1
        for y in (reversed(range(n)) if up else range(n)):
            for col in (x,x-1):
                if base[y][col] is None:
                    positions.append((col,y))
        up, x = not up, x-2
    bits.extend([0]*(len(positions)-len(bits)))
    candidates = []
    for mask in range(8):
        grid = [row[:] for row in base]
        format_info(grid,mask)
        for (x,y), bit in zip(positions,bits):
            product = x*y
            values = ((x+y)%2, y%2, x%3, (x+y)%3, (y//2+x//3)%2,
                      product%2 + product%3, (product%2+product%3)%2, ((x+y)%2+product%3)%2)
            grid[y][x] = bit ^ int(values[mask] == 0)
        candidates.append(grid)
    return min(candidates, key=penalty)


def png(text, scale=10):
    grid = matrix(text)
    size = len(grid)+8
    image = Image.new("L", (size,size), 255)
    for y,row in enumerate(grid):
        for x,black in enumerate(row):
            if black:
                image.putpixel((x+4,y+4), 0)
    stream = BytesIO()
    image.resize((size*scale, size*scale), Image.Resampling.NEAREST).save(stream, "PNG")
    return stream.getvalue()
