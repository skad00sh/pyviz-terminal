"""Graph problems shared by the tests."""

from tests.programs import solution

# Breadth first, with the graph as a list and flags for visited nodes.
PATHS = solution(
    "bfs(self, graph: List[List[int]], start: int) -> List[int]",
    """\
seen = [False] * len(graph)
seen[start] = True
order, queue = [], deque([start])
while queue:
    node = queue.popleft()
    order.append(node)
    for nei in graph[node]:
        if not seen[nei]:
            seen[nei] = True
            queue.append(nei)
return order""",
)

# Depth first over a dict that is built from a list of edges.
COURSES = solution(
    "canFinish(self, n: int, prerequisites: List[List[int]]) -> bool",
    """\
nexts = defaultdict(list)
for a, b in prerequisites:
    nexts[b].append(a)
path, done = set(), set()
def dfs(course):
    if course in path:
        return False
    if course in done:
        return True
    path.add(course)
    for other in nexts[course]:
        if not dfs(other):
            return False
    path.remove(course)
    done.add(course)
    return True
return all(dfs(c) for c in range(n))""",
)

# Shortest paths, with a weight on each edge.
DIJKSTRA = solution(
    "delay(self, times: List[List[int]], n: int, k: int) -> int",
    """\
adj = [[] for _ in range(n + 1)]
for u, v, w in times:
    adj[u].append((v, w))
heap, visited, t = [(0, k)], set(), 0
while heap:
    d, node = heapq.heappop(heap)
    if node in visited:
        continue
    visited.add(node)
    t = d
    for nei, w in adj[node]:
        if nei not in visited:
            heapq.heappush(heap, (d + w, nei))
return t if len(visited) == n else -1""",
)
