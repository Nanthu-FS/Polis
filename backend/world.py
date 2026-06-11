"""The town of Polis: tile map, buildings, and pathfinding.

Tile codes (sent to the client as a flat grid):
  0 grass   1 road    2 plaza   3 water   4 bridge  5 floor (indoor)
  6 wall    7 door    8 tree    9 farm    10 dock   11 sand
"""
import heapq
import random

W, H = 60, 42

GRASS, ROAD, PLAZA, WATER, BRIDGE, FLOOR, WALL, DOOR, TREE, FARM, DOCK, SAND = range(12)

WALKABLE = {GRASS, ROAD, PLAZA, BRIDGE, FLOOR, DOOR, FARM, DOCK, SAND}


class Building:
    def __init__(self, key, name, x, y, w, h, door, kind):
        self.key = key
        self.name = name
        self.x, self.y, self.w, self.h = x, y, w, h
        self.door = door          # (x, y) tile just outside, on the road side
        self.kind = kind          # 'home' | 'work' | 'social' | 'civic'

    def interior(self):
        """Walkable interior tiles."""
        return [(ix, iy) for ix in range(self.x + 1, self.x + self.w - 1)
                for iy in range(self.y + 1, self.y + self.h - 1)]

    def spot(self, rng):
        cells = self.interior()
        return rng.choice(cells) if cells else self.door

    def contains(self, x, y):
        return self.x <= x < self.x + self.w and self.y <= y < self.y + self.h


# ---------------------------------------------------------------- town layout
# Hand-laid. The river runs down the east side with a dock; a road ring
# surrounds the central plaza; homes fill the west and south.

BUILDINGS = [
    # key, name, x, y, w, h, door(x,y) on road, kind
    Building("cafe",     "The Kettle Cafe",    20,  8, 7, 5, (23, 13), "social"),
    Building("bakery",   "Marrow & Crust",     28,  8, 6, 5, (30, 13), "work"),
    Building("market",   "Polis Market",       35,  8, 8, 6, (38, 14), "work"),
    Building("tavern",   "The Tin Lantern",    20, 22, 7, 6, (23, 21), "social"),
    Building("clinic",   "Polis Clinic",       28, 22, 6, 5, (30, 21), "civic"),
    Building("townhall", "Town Hall",          35, 22, 8, 6, (38, 21), "civic"),
    Building("library",  "The Archive",        12,  8, 6, 6, (14, 14), "civic"),
    Building("theatre",  "The Mask Theatre",   12, 22, 6, 6, (14, 21), "social"),
    Building("workshop", "Forge & Fix",        44, 16, 6, 5, (43, 18), "work"),
    Building("farm",     "Northwind Farm",      3,  2, 8, 6, (8, 8),   "work"),
    # homes — west column
    Building("h_birch",  "Birch House",         3, 12, 5, 4, (7, 14),  "home"),
    Building("h_alder",  "Alder House",         3, 17, 5, 4, (7, 19),  "home"),
    Building("h_rowan",  "Rowan House",         3, 22, 5, 4, (7, 24),  "home"),
    Building("h_aspen",  "Aspen House",         3, 27, 5, 4, (7, 29),  "home"),
    # homes — south row
    Building("h_moss",   "Moss Cottage",       12, 32, 5, 4, (14, 31), "home"),
    Building("h_fern",   "Fern Cottage",       18, 32, 5, 4, (20, 31), "home"),
    Building("h_clay",   "Clay Cottage",       24, 32, 5, 4, (26, 31), "home"),
    Building("h_slate",  "Slate Cottage",      30, 32, 5, 4, (32, 31), "home"),
    Building("h_brick",  "Brick Cottage",      36, 32, 5, 4, (38, 31), "home"),
    Building("h_pine",   "Pine Cottage",       42, 32, 5, 4, (44, 31), "home"),
    # north-east homes
    Building("h_reed",   "Reed House",         44,  3, 5, 4, (46, 8),  "home"),
    Building("h_wren",   "Wren House",         38,  2, 5, 4, (40, 7),  "home"),
]

BUILDINGS_BY_KEY = {b.key: b for b in BUILDINGS}

# Outdoor named places agents can go to.
PLACES = {
    "plaza": {"name": "Town Plaza", "tiles": "plaza"},
    "dock":  {"name": "River Dock", "tiles": "dock"},
    "park":  {"name": "South Park", "tiles": "park"},
}


def build_map():
    rng = random.Random(7)
    grid = [[GRASS] * W for _ in range(H)]

    def fill(x, y, w, h, t):
        for j in range(y, y + h):
            for i in range(x, x + w):
                if 0 <= i < W and 0 <= j < H:
                    grid[j][i] = t

    # river along the east edge
    fill(53, 0, 7, H, WATER)
    fill(52, 0, 1, H, SAND)
    # bridge to nowhere-ville (east bank footpath)
    fill(53, 18, 7, 2, BRIDGE)

    # road network
    fill(8, 7, 38, 2, ROAD)        # north road
    fill(8, 20, 38, 2, ROAD)       # mid road
    fill(8, 30, 38, 2, ROAD)       # south road
    fill(8, 7, 2, 25, ROAD)        # west avenue
    fill(44, 7, 2, 15, ROAD)       # east avenue
    fill(26, 14, 2, 7, ROAD)       # plaza connector N
    fill(45, 18, 5, 2, ROAD)       # road to bridge
    fill(20, 14, 18, 6, PLAZA)     # central plaza
    fill(26, 31, 2, 1, ROAD)

    # dock
    fill(50, 16, 3, 6, DOCK)

    # park (south-east green)
    for (tx, ty) in [(48, 28), (50, 26), (47, 25), (49, 31), (46, 30), (51, 24)]:
        grid[ty][tx] = TREE

    # buildings
    for b in BUILDINGS:
        fill(b.x, b.y, b.w, b.h, WALL)
        fill(b.x + 1, b.y + 1, b.w - 2, b.h - 2, FLOOR)
        dx, dy = b.door
        # carve a door through the wall between door tile and interior
        best = min(b.interior(), key=lambda c: abs(c[0] - dx) + abs(c[1] - dy))
        cx, cy = dx, dy
        while (cx, cy) != best:
            if b.contains(cx, cy):
                grid[cy][cx] = DOOR if grid[cy][cx] == WALL else FLOOR
            cx += (1 if best[0] > cx else -1 if best[0] < cx else 0)
            if (cx, cy) == best:
                break
            cy += (1 if best[1] > cy else -1 if best[1] < cy else 0)

    # farm field
    fill(3, 2, 8, 6, FARM)
    fill(3, 2, 8, 1, WALL)  # top fence line look
    grid[2][3] = FARM

    # scatter trees on open grass
    for _ in range(90):
        x, y = rng.randrange(W), rng.randrange(H)
        if grid[y][x] == GRASS and rng.random() < 0.5:
            grid[y][x] = TREE

    return grid


GRID = build_map()


def place_tiles(place_key):
    """Walkable tiles for a named outdoor place."""
    if place_key == "plaza":
        return [(x, y) for y in range(14, 20) for x in range(20, 38) if GRID[y][x] == PLAZA]
    if place_key == "dock":
        return [(x, y) for y in range(16, 22) for x in range(50, 53) if GRID[y][x] == DOCK]
    if place_key == "park":
        return [(x, y) for y in range(24, 32) for x in range(46, 52) if GRID[y][x] == GRASS]
    return []


def is_walkable(x, y):
    return 0 <= x < W and 0 <= y < H and GRID[y][x] in WALKABLE


def find_path(start, goal):
    """A* on the tile grid. Returns list of (x,y) excluding start, or []."""
    if start == goal:
        return []
    if not is_walkable(*goal):
        return []
    openq = [(0, start)]
    came, gscore = {}, {start: 0}
    while openq:
        _, cur = heapq.heappop(openq)
        if cur == goal:
            path = [cur]
            while path[-1] in came:
                path.append(came[path[-1]])
            path.reverse()
            return path[1:]
        cx, cy = cur
        for nx, ny in ((cx+1, cy), (cx-1, cy), (cx, cy+1), (cx, cy-1)):
            if not is_walkable(nx, ny):
                continue
            ng = gscore[cur] + 1
            if ng < gscore.get((nx, ny), 1 << 30):
                gscore[(nx, ny)] = ng
                came[(nx, ny)] = cur
                f = ng + abs(nx - goal[0]) + abs(ny - goal[1])
                heapq.heappush(openq, (f, (nx, ny)))
    return []


def location_name(x, y):
    """Human name for a tile."""
    for b in BUILDINGS:
        if b.contains(x, y):
            return b.name
    if GRID[y][x] == PLAZA:
        return "Town Plaza"
    if GRID[y][x] == DOCK:
        return "River Dock"
    if GRID[y][x] == ROAD:
        return "the street"
    return "the outskirts"


def destination_tiles(dest_key, rng):
    """Resolve a destination key (building key or place key) to a target tile."""
    if dest_key in BUILDINGS_BY_KEY:
        return BUILDINGS_BY_KEY[dest_key].spot(rng)
    tiles = place_tiles(dest_key)
    if tiles:
        return rng.choice(tiles)
    return None
