"""Build a printable dispatch report from a completed scenario export."""
from decimal import Decimal, ROUND_HALF_UP
from io import BytesIO
from math import cos, isfinite, radians

from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas


WIDTH, HEIGHT = A4
MARGIN = 42
CONTENT = WIDTH - 2 * MARGIN
INK = HexColor("#142E38")
MUTED = HexColor("#4D6369")
GREEN = HexColor("#00634E")
MINT = HexColor("#A5E7C8")
PALE = HexColor("#E9F4EF")
LINE = HexColor("#CADCD5")
ROUTE_COLORS = tuple(map(HexColor, (
    "#08715E", "#584A9B", "#A34A58", "#24599F", "#7B5C18", "#A03B74",
)))
STATUSES = ("OPTIMAL", "FEASIBLE")


def record(value, label):
    if not isinstance(value, dict):
        raise ValueError(f"Missing or invalid {label}.")
    return value


def records(value, limit, label):
    if not isinstance(value, list) or not 1 <= len(value) <= limit:
        raise ValueError(f"The report needs between 1 and {limit} {label}.")
    return value


def number(value, label, minimum=0, maximum=1e9):
    if (type(value) not in (int, float) or not minimum <= value <= maximum
            or not isfinite(value)):
        raise ValueError(f"Invalid {label} in the scenario.")
    return value


def money(value):
    amount = Decimal(str(value)).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)
    return f"INR {amount:,.2f}"


def identifier(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 60 or not value.isprintable():
        raise ValueError("The scenario contains an invalid identifier.")
    return value


def coordinate(pair):
    if not isinstance(pair, list) or len(pair) != 2:
        raise ValueError("The scenario contains an invalid map point.")
    return number(pair[0], "latitude", -90, 90), number(pair[1], "longitude", -180, 180)


def indexed_points(value, limit, label):
    rows = {}
    for row in records(value, limit, label):
        row = record(row, label)
        key = identifier(row.get("id"))
        coordinate([row.get("lat"), row.get("lon")])
        if key in rows:
            raise ValueError(f"The scenario contains duplicate {label}.")
        rows[key] = row
    return rows


def validate(payload):
    """Keep malformed replay data out of the renderer and check route coverage."""
    payload = record(payload, "scenario export")
    if payload.get("format") != "dispatch-lab-planner" or payload.get("version") != 1:
        raise ValueError("Use a scenario exported by Dispatch Lab.")
    scenario = record(payload.get("scenario"), "scenario")
    placement = record(scenario.get("placement"), "warehouse placement")
    demand = record(scenario.get("demand"), "demand")
    assignment = record(scenario.get("assignment"), "warehouse assignment")
    routing = record(scenario.get("routing"), "driver routes")
    if assignment.get("status") not in STATUSES or routing.get("status") not in STATUSES:
        raise ValueError("Complete the warehouse and driver solves before generating a report.")
    deadline = number(demand.get("minutes"), "delivery deadline", 5, 120)
    number(demand.get("reachKm", 5), "road reach", 1, 30)
    if demand.get("traffic") not in ("normal", "peak"):
        raise ValueError("Invalid traffic setting in the scenario.")
    warehouses = indexed_points(placement.get("warehouses"), 24, "warehouses")
    orders = indexed_points(demand.get("orders"), 200, "orders")
    assigned = {}
    for row in records(assignment.get("assignments"), 200, "assigned orders"):
        row = record(row, "assigned order")
        order = identifier(row.get("orderId"))
        warehouse = identifier(row.get("warehouseId"))
        if order not in orders or warehouse not in warehouses or order in assigned:
            raise ValueError("The warehouse assignment does not match the scenario orders.")
        assigned[order] = warehouse
    active_ids = records(assignment.get("active"), 24, "active warehouses")
    active = {identifier(value) for value in active_ids}
    if len(active) != len(active_ids) or assigned.keys() != orders.keys() or set(assigned.values()) != active:
        raise ValueError("The warehouse assignment does not cover the scenario.")
    visited = set()
    routes = records(routing.get("routes"), 200, "driver routes")
    total_points = 0
    for route in routes:
        route = record(route, "driver route")
        warehouse = identifier(route.get("warehouseId"))
        stops = records(route.get("orderIds"), 8, "stops per route")
        etas = records(route.get("etas"), 8, "handover times per route")
        if len(stops) != len(etas):
            raise ValueError("Each route stop needs a handover time.")
        duration = number(route.get("minutes"), "round-trip time")
        number(route.get("km"), "round-trip distance")
        previous = 0
        for stop, eta in zip(stops, etas):
            stop = identifier(stop)
            if stop in visited or assigned.get(stop) != warehouse:
                raise ValueError("The routes do not match the warehouse assignment.")
            previous = number(eta, "handover time", previous, min(deadline, duration))
            visited.add(stop)
        points = records(route.get("points"), 250000, "points on a route")
        total_points += len(points)
        if total_points > 250000:
            raise ValueError("The scenario contains too many route points for one report.")
        for point in points:
            coordinate(point)
    if visited != orders.keys():
        raise ValueError("The routes do not cover the full order wave.")
    for result_key, upper in (("assignment", len(active)), ("routing", len(routes))):
        result = scenario[result_key]
        if result.get("bound") is not None:
            number(result["bound"], "solver lower bound", 0, upper)
    for policy, trips in (("baseline", len(orders)), ("optimized", len(routes))):
        stats = record(routing.get(policy), f"{policy} metrics")
        if stats.get("drivers") != trips or stats.get("served") != len(orders):
            raise ValueError("The comparison metrics do not match the routes.")
        for key in ("km", "minutes", "latestMinutes", "fuelCost", "driverCost", "warehouseCost", "cost"):
            number(stats.get(key), key, 0, deadline if key == "latestMinutes" else 1e9)
    assumptions = record(routing.get("assumptions"), "cost assumptions")
    for key in ("fuelPrice", "mileage", "driverRate", "warehouseCost"):
        number(assumptions.get(key), key, .1 if key == "mileage" else 0, 10000)
    return scenario, warehouses, orders


def text(page, x, y, copy, size=10, *, color=INK, bold=False, max_width=None, right=False):
    font = "Helvetica-Bold" if bold else "Helvetica"
    value = " ".join(str(copy).split())
    if max_width is not None and stringWidth(value, font, size) > max_width:
        # Trim the longest labels before they reach the next table column.
        value = value[:int(max_width / size * 3)]
        while stringWidth(value + "...", font, size) > max_width and value:
            value = value[:-1]
        value += "..."
    page.setFillColor(color)
    page.setFont(font, size)
    if right:
        page.drawRightString(x, y, value)
    else:
        page.drawString(x, y, value)


def rect(page, x, y, w, h, color):
    page.setFillColor(color)
    page.rect(x, y, w, h, stroke=0, fill=1)


def rule(page, y):
    page.setStrokeColor(LINE)
    page.setLineWidth(.55)
    page.line(MARGIN, y, WIDTH - MARGIN, y)


def footer(page):
    rule(page, 38)
    text(page, MARGIN, 24, "Dispatch Lab   /   Bengaluru last-mile delivery simulation", 8, color=MUTED)
    text(page, WIDTH - MARGIN, 24, f"{page.getPageNumber():02}", 8, color=MUTED, right=True)


def headline(page, title, subtitle):
    rect(page, 0, HEIGHT - 134, WIDTH, 134, INK)
    rect(page, MARGIN, HEIGHT - 37, 34, 3, MINT)
    text(page, MARGIN, HEIGHT - 58, "DISPATCH LAB", 10, color=MINT, bold=True)
    text(page, MARGIN, HEIGHT - 93, title, 31, color=white, bold=True)
    text(page, MARGIN, HEIGHT - 113, subtitle, 10, color=white)


def route_map(page, warehouses, orders, routes, active):
    x, y, w, h = MARGIN, 101, CONTENT, 176
    map_w = w - 131
    rect(page, x, y, w, h, PALE)
    points = [(site["lat"], site["lon"]) for site in (*warehouses.values(), *orders.values())]
    points.extend(point for route in routes for point in route["points"])
    south = min(lat for lat, _ in points)
    north = max(lat for lat, _ in points)
    west = min(lon for _, lon in points)
    east = max(lon for _, lon in points)
    mid_lat, mid_lon = (south + north) / 2, (west + east) / 2
    aspect = cos(radians(mid_lat))
    scale = min((map_w - 28) / max((east - west) * aspect, .002), (h - 22) / max(north - south, .002))
    colors = {hub: ROUTE_COLORS[i % len(ROUTE_COLORS)] for i, hub in enumerate(active)}

    def project(lat, lon):
        return x + map_w / 2 + (lon - mid_lon) * scale * aspect, y + h / 2 + (lat - mid_lat) * scale

    page.setLineWidth(.28)
    page.setStrokeColor(LINE)
    for line_x in range(int(x) + 25, int(x + map_w), 35):
        page.line(line_x, y + 8, line_x, y + h - 8)
    for line_y in range(y + 16, y + h, 27):
        page.line(x + 8, line_y, x + map_w - 8, line_y)
    page.setLineWidth(.67)
    page.setLineJoin(1)
    page.setLineCap(1)
    for route in routes:
        path = page.beginPath()
        path.moveTo(*project(*route["points"][0]))
        for lat, lon in route["points"][1:]:
            path.lineTo(*project(lat, lon))
        page.setStrokeColor(colors[route["warehouseId"]])
        page.drawPath(path)
    page.setFillColor(MUTED)
    for order in orders.values():
        page.circle(*project(order["lat"], order["lon"]), 1.05, stroke=0, fill=1)
    for key, site in warehouses.items():
        px, py = project(site["lat"], site["lon"])
        if key in colors:
            rect(page, px - 2.2, py - 2.2, 4.4, 4.4, colors[key])
        else:
            page.setStrokeColor(MUTED)
            page.setLineWidth(.6)
            page.rect(px - 1.8, py - 1.8, 3.6, 3.6)

    key_x = x + map_w + 12
    text(page, key_x, y + h - 20, "MAP KEY", 9, bold=True, color=GREEN)
    page.setLineWidth(1)
    page.setStrokeColor(GREEN)
    page.line(key_x, y + h - 38, key_x + 12, y + h - 38)
    text(page, key_x + 17, y + h - 41, "Driver route", 8.5)
    rect(page, key_x + 4, y + h - 57, 5, 5, GREEN)
    text(page, key_x + 17, y + h - 57, "Active warehouse", 8.5)
    page.setStrokeColor(MUTED)
    page.rect(key_x + 4, y + h - 75, 5, 5)
    text(page, key_x + 17, y + h - 75, "Unused candidate", 8.5)
    page.setFillColor(MUTED)
    page.circle(key_x + 6.5, y + h - 90, 1.4, stroke=0, fill=1)
    text(page, key_x + 17, y + h - 93, "Delivery stop", 8.5)
    text(page, key_x, y + 34, "North is up", 8.5, color=MUTED)
    text(page, key_x, y + 19, "Road paths on a grid", 8.5, color=MUTED)


def comparison(page, baseline, plan):
    difference = baseline["cost"] - plan["cost"]
    if difference >= 0:
        caption = f"{money(difference)} saved"
    else:
        caption = f"{money(-difference)} higher cost"
    if baseline["cost"]:
        caption += f" ({abs(difference) / baseline['cost']:.1%})"
    text(page, MARGIN, 501, "Operating comparison", 16, bold=True)
    text(page, WIDTH - MARGIN, 501, caption, 11, bold=True, color=GREEN, right=True)
    text(page, MARGIN, 484, "Same orders and assigned warehouses in both plans.", 9, color=MUTED)
    rect(page, MARGIN, 450, CONTENT, 24, INK)
    text(page, MARGIN + 10, 459, "Measure", 9.5, color=white, bold=True)
    text(page, MARGIN + 357, 459, "One trip per order", 9.5, color=white, bold=True, right=True)
    text(page, WIDTH - MARGIN - 10, 459, "Optimized routes", 9.5, color=white, bold=True, right=True)
    rows = (
        ("Driver trips", "drivers", "{:,.0f}"),
        ("Round-trip distance", "km", "{:,.1f} km"),
        ("Driver operating time", "minutes", "{:,.1f} min"),
        ("Latest handover", "latestMinutes", "{:,.1f} min"),
        ("Estimated wave cost", "cost", None),
    )
    for i, (label, key, fmt) in enumerate(rows):
        y = 437 - i * 24
        if i % 2 == 0:
            rect(page, MARGIN, y - 11, CONTENT, 24, PALE)
        text(page, MARGIN + 10, y, label, 10, bold=i == len(rows) - 1)
        format_value = fmt.format if fmt else money
        text(page, MARGIN + 357, y, format_value(baseline[key]), 10, right=True)
        text(page, WIDTH - MARGIN - 10, y, format_value(plan[key]), 10, bold=True, right=True)


def summary_page(page, scenario, warehouses, orders):
    placement, demand, assignment, routing = (scenario[key] for key in ("placement", "demand", "assignment", "routing"))
    routes = routing["routes"]
    deadline = demand["minutes"]
    latest = max(max(route["etas"]) for route in routes)
    reach = demand.get("reachKm", 5)
    traffic = "Normal traffic" if demand["traffic"] == "normal" else "Peak traffic (1.45x)"
    headline(page, "Scenario evaluation", f"Bengaluru delivery wave   /   {deadline:g} min deadline   /   {traffic}")
    cards = (
        (f"{len(orders)} / {len(orders)}", "Orders planned"),
        (f"{len(assignment['active'])} of {len(warehouses)}", "Warehouses active"),
        (str(len(routes)), "Driver trips"),
        (f"{latest:.1f} min", "Latest handover"),
    )
    gap = 8
    tile = (CONTENT - 3 * gap) / 4
    for i, (metric, label) in enumerate(cards):
        x = MARGIN + i * (tile + gap)
        rect(page, x, 610, tile, 70, PALE)
        text(page, x + 10, 645, metric, 21, color=GREEN, bold=True)
        text(page, x + 10, 625, label, 9)

    mode = {
        "planned": "Planned corridors", "random": "Spaced random", "instamart": "Instamart sample",
        "imported": "Imported candidates", "manual": "Map-picked warehouses",
    }.get(str(placement.get("mode")), "Saved candidates")
    activity = {"low": "Low", "high": "High"}.get(str(placement.get("activity")), "Unspecified")
    text(page, MARGIN, 591, f"Placement  {mode}   /   Background load  {activity}   /   Road reach  {reach:g} km", 9, color=MUTED)
    seeds = "   /   ".join(
        f"{label} seed  {source['seed']}" for label, source in (("Placement", placement), ("Demand", demand))
        if type(source.get("seed")) is int
    )
    if seeds:
        text(page, MARGIN, 577, seeds, 9, color=MUTED)
    rule(page, 567)
    statuses = []
    for label, result in (("Warehouses", assignment), ("Drivers", routing)):
        annotation = f"{label}  {result['status']}"
        if result.get("bound") is not None:
            annotation += f" (lower bound {result['bound']:g})"
        statuses.append(annotation)
    text(page, MARGIN, 551, "   /   ".join(statuses), 9.5, bold=True)
    text(page, MARGIN, 536, "The driver result applies to this warehouse assignment. Costs are simulated.", 8.5, color=MUTED)
    comparison(page, routing["baseline"], routing["optimized"])
    text(page, MARGIN, 293, "Planned routes across Bengaluru", 16, bold=True)
    route_map(page, warehouses, orders, routes, assignment["active"])
    text(page, MARGIN, 88, "Road geometry from OpenStreetMap contributors (ODbL).", 8, color=MUTED)
    a = routing["assumptions"]
    text(page, MARGIN, 66, f"Cost inputs  INR {a['fuelPrice']:g}/L fuel at {a['mileage']:g} km/L, INR {a['driverRate']:g}/driver-hour,", 8, color=MUTED)
    text(page, MARGIN, 54, f"and INR {a['warehouseCost']:g} per active warehouse. Driver time includes dispatch, handover and return.", 8, color=MUTED)
    footer(page)
    page.showPage()


def manifest_page(page, routes, warehouses, orders):
    y = 0
    for i, route in enumerate(routes, 1):
        stops = route["orderIds"]
        if y - 29 - 19 * len(stops) < 52:
            if i != 1:
                footer(page)
                page.showPage()
            headline(page, "Route manifest", "Stops in visit order. Handover times are minutes after the order wave opens.")
            y = 673
            text(page, MARGIN + 26, y + 8, "ORDER", 8, bold=True, color=MUTED)
            text(page, MARGIN + 118, y + 8, "DELIVERY LOCATION", 8, bold=True, color=MUTED)
            text(page, WIDTH - MARGIN - 8, y + 8, "HANDOVER", 8, bold=True, color=MUTED, right=True)
        warehouse = route["warehouseId"]
        site = warehouses[warehouse]
        label = f"Driver {i:02}  /  {warehouse}  {site.get('name') or ''}"
        rect(page, MARGIN, y - 23, CONTENT, 23, PALE)
        text(page, MARGIN + 8, y - 15, label, 10, color=GREEN, bold=True, max_width=315)
        text(page, WIDTH - MARGIN - 8, y - 15, f"Return {route['minutes']:.1f} min   /   {route['km']:.1f} km", 9, right=True)
        y -= 23
        for index, (stop, eta) in enumerate(zip(stops, route["etas"]), 1):
            order = orders[stop]
            coordinates = f"{order['lat']:.5f}, {order['lon']:.5f}"
            description = order.get("clean") or order.get("address") or order.get("name") or coordinates
            text(page, MARGIN + 8, y - 13, str(index), 8.5, color=MUTED)
            text(page, MARGIN + 26, y - 13, stop, 9, bold=True, max_width=85)
            text(page, MARGIN + 118, y - 13, description, 9, max_width=290)
            text(page, WIDTH - MARGIN - 8, y - 13, f"{eta:.1f} min", 9, right=True)
            y -= 19
        y -= 6
    footer(page)
    page.showPage()


def scenario_pdf(payload):
    scenario, warehouses, orders = validate(payload)
    output = BytesIO()
    page = Canvas(output, pagesize=A4, pageCompression=1)
    page.setTitle("Dispatch Lab | Scenario evaluation")
    page.setAuthor("Dispatch Lab")
    page.setCreator("Dispatch Lab")
    summary_page(page, scenario, warehouses, orders)
    manifest_page(page, scenario["routing"]["routes"], warehouses, orders)
    page.save()
    return output.getvalue()
