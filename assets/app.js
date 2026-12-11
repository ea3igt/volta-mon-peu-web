import * as d3 from "https://esm.sh/d3@7.9.0";
import world from "https://esm.sh/@d3-maps/atlas@1.0.0/world/countries/countries-50m";
import { feature } from "https://esm.sh/topojson-client@3.1.0";

const number0 = new Intl.NumberFormat("ca-ES", { maximumFractionDigits: 0 });
const number1 = new Intl.NumberFormat("ca-ES", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const number2 = new Intl.NumberFormat("ca-ES", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const dateFormatter = new Intl.DateTimeFormat("ca-ES", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
const shortDateFormatter = new Intl.DateTimeFormat("ca-ES", { day: "numeric", month: "short", timeZone: "UTC" });
const updateDateTimeFormatter = new Intl.DateTimeFormat("ca-ES", {
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
  timeZone: "Europe/Madrid",
});
const cardinalLabels = {
  north: ["N", "Més al nord"],
  south: ["S", "Més al sud"],
  east: ["E", "Més a l’est"],
  west: ["O", "Més a l’oest"],
};
const territoryLocationPhrases = {
  "Catalunya": "a Catalunya",
  "Espanya": "a Espanya",
  "França": "a França",
  "Itàlia": "a Itàlia",
  "Croàcia": "a Croàcia",
  "Montenegro": "a Montenegro",
  "Albània": "a Albània",
  "Grècia": "a Grècia",
  "Turquia": "a Turquia",
  "Geòrgia": "a Geòrgia",
  "Oʻzbekiston": "a l’Oʻzbekiston",
  "Tadjikistan": "al Tadjikistan",
  "Xina": "a la Xina",
};

let stats;

function formatDate(value, short = false) {
  if (!value) return "—";
  const date = new Date(`${value.slice(0, 10)}T00:00:00Z`);
  return (short ? shortDateFormatter : dateFormatter).format(date).replace(/\.$/, "");
}

function formatUpdateDateTime(value) {
  if (!value) return "—";
  return `${updateDateTimeFormatter.format(new Date(value))} h`;
}

function formatJourneyTitle(territory) {
  if (!territory) return "Recorregut en curs";
  const location = territoryLocationPhrases[territory];
  return location ? `Ara, ${location}` : `Ubicació actual: ${territory}`;
}

function formatLocal(value, seconds = false) {
  if (!value) return "—";
  const [day, time] = value.split("T");
  return `${formatDate(day)} · ${time.slice(0, seconds ? 8 : 5)} h`;
}

function localInterval(event) {
  if (!event.local_time) return formatDate(event.date);
  const start = event.local_time.split("T")[1].slice(0, 8);
  const end = event.end_local_time?.split("T")[1].slice(0, 8);
  return `${formatDate(event.date)} · ${start}${end && end !== start ? ` — ${end}` : ""} h`;
}

function coordinates(record) {
  const lat = `${number1.format(Math.abs(record.lat))}° ${record.lat >= 0 ? "N" : "S"}`;
  const lon = `${number1.format(Math.abs(record.lon))}° ${record.lon >= 0 ? "E" : "O"}`;
  return `${lat} · ${lon}`;
}

function coordinatesPrecise(record) {
  const lat = `${Math.abs(record.lat).toLocaleString("ca-ES", { minimumFractionDigits: 5, maximumFractionDigits: 5 })}° ${record.lat >= 0 ? "N" : "S"}`;
  const lon = `${Math.abs(record.lon).toLocaleString("ca-ES", { minimumFractionDigits: 5, maximumFractionDigits: 5 })}° ${record.lon >= 0 ? "E" : "O"}`;
  return `${lat} · ${lon}`;
}

function setText(id, text) {
  document.getElementById(id).textContent = text;
}

function detailItem(label, value, context = "", meta = "") {
  const item = document.createElement("div");
  item.innerHTML = `<dt>${label}</dt><dd>${value}</dd>${context ? `<span>${context}</span>` : ""}${meta ? `<span>${meta}</span>` : ""}`;
  return item;
}

function journeyDay(value) {
  if (!value) return null;
  const start = stats.meta.journey_start_date || "2025-11-30";
  const day = Math.round((Date.parse(`${value.slice(0, 10)}T00:00:00Z`) - Date.parse(`${start}T00:00:00Z`)) / 86400000) + 1;
  return Number.isInteger(day) && day >= 1 ? day : null;
}

function journeyDayElement(value, compact = false) {
  const day = journeyDay(value);
  if (day == null) return document.createTextNode("");
  const candidates = (stats.youtube?.videos || []).filter(video =>
    /^[A-Za-z0-9_-]{11}$/.test(video.id) && video.days?.includes(day));
  const chapter = candidates.length === 1 ? candidates[0] : null;
  const element = document.createElement(chapter ? "a" : "span");
  const label = `Dia ${number0.format(day)} del viatge`;
  element.textContent = compact ? number0.format(day) : label;
  if (chapter) {
    element.href = `https://www.youtube.com/watch?v=${chapter.id}`;
    element.target = "_blank";
    element.rel = "noopener noreferrer";
    element.title = chapter.title;
    if (compact) element.setAttribute("aria-label", label);
  }
  return element;
}

function datedDetailItem(label, value, record, dateLabel, meta) {
  const item = detailItem(label, value, "", meta);
  const timing = document.createElement("span");
  timing.className = "detail-date";
  timing.append(document.createTextNode(dateLabel));
  if (journeyDay(record.date) != null) {
    timing.append(document.createTextNode(" · "), journeyDayElement(record.date));
  }
  item.insertBefore(timing, item.querySelector("span"));
  return item;
}

function renderTextContent() {
  const { summary, meta } = stats;
  setText("trajecte-title", formatJourneyTitle(meta.current_territory));
  setText("update-status", `Dades disponibles fins al ${formatDate(meta.data_as_of)}\nÚltima actualització ${formatUpdateDateTime(meta.updated_at)}`);
  setText("journey-period", `${formatDate(summary.first_date)} — ${formatDate(summary.last_date)}`);
  setText("total-km", `${number1.format(summary.total_km)} km`);
  setText("route-ratio", `${number2.format(summary.route_ratio)}× la distància en línia recta · ${number1.format(summary.straight_km)} km`);
  setText("walking-days", `${number0.format(summary.walking_days)} de ${number0.format(summary.natural_days)}`);
  setText("walking-average", `${number1.format(summary.walking_average_km)} km per dia caminant`);
  setText("territories", number0.format(summary.territories));
  setText("track-count", `${number0.format(summary.tracks)} tracks GPX`);
  setText("natural-average", `${number1.format(summary.natural_average_km)} km per dia natural`);
}

function renderMilestones() {
  const { milestones, summary } = stats;
  const speed = milestones.speed_max_5min;
  const altitude = milestones.altitude_max;
  const items = [
    ["Etapa més llarga", `${number1.format(milestones.longest_stage.km)} km`, `${formatDate(milestones.longest_stage.date, true)} · ${milestones.longest_stage.country}`, milestones.longest_stage.date],
    ["Ratxa més llarga", `${milestones.longest_streak.days} dies`, `${formatDate(milestones.longest_streak.start, true)} — ${formatDate(milestones.longest_streak.end)}`],
    ["Velocitat màxima", `${number1.format(speed.value)} km/h`, `finestra sostinguda de 5 min · ${formatDate(speed.date, true)} · ${speed.country}`, speed.date],
    ["Altitud màxima", `${number0.format(altitude.value)} m`, `${formatDate(altitude.date, true)} · ${altitude.country}`, altitude.date],
    ["Desnivell positiu", `≈${number0.format(milestones.elevation_gain_m)} m`, "estimació calculada a partir dels GPX"],
    ["Dia amb més desnivell positiu", `≈${number0.format(milestones.elevation_gain_max_day.m)} m`, `${formatDate(milestones.elevation_gain_max_day.date)} · ${milestones.elevation_gain_max_day.countries.join(" · ")}`, milestones.elevation_gain_max_day.date],
    ["Pausa més llarga", `${milestones.longest_pause.days} dies`, `${formatDate(milestones.longest_pause.start, true)} — ${formatDate(milestones.longest_pause.end)}`],
    ["Ruta / línia recta", `${number2.format(summary.route_ratio)}×`, `${number0.format(summary.total_km)} vs. ${number0.format(summary.straight_km)} km`],
  ];
  const container = document.getElementById("milestone-grid");
  container.replaceChildren(...items.map(([label, value, context, date]) => {
    const item = detailItem(label, value, context);
    if (date && journeyDay(date) != null) {
      const line = item.querySelector("span");
      line.className = "milestone-date";
      line.append(document.createTextNode(" · "), journeyDayElement(date));
    }
    return item;
  }));
}

function renderDistanceMilestones() {
  const rows = (stats.distance_milestones || []).map(record => {
    const row = document.createElement("tr");
    const km = document.createElement("th");
    km.scope = "row";
    km.textContent = `${number0.format(record.km)} km`;
    const moment = document.createElement("td");
    const time = document.createElement("time");
    if (record.local_time) time.dateTime = record.local_time;
    time.textContent = record.local_time ? formatLocal(record.local_time, true) : `${formatDate(record.date)} · hora no disponible`;
    moment.append(time);
    if (record.local_time) {
      const offset = record.local_time.endsWith("Z") ? "+00:00" : record.local_time.slice(-6);
      const zone = document.createElement("span");
      zone.className = "milestone-time-zone";
      zone.textContent = `UTC${offset}`;
      moment.append(zone);
    }
    const day = document.createElement("td");
    day.append(journeyDayElement(record.date, true));
    const position = document.createElement("td");
    if (Number.isFinite(record.lat) && Number.isFinite(record.lon)) {
      const link = document.createElement("a");
      link.href = `https://www.openstreetmap.org/?mlat=${record.lat}&mlon=${record.lon}#map=17/${record.lat}/${record.lon}`;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = coordinatesPrecise(record);
      link.setAttribute("aria-label", `Veure la fita de ${number0.format(record.km)} km al mapa: ${coordinatesPrecise(record)}`);
      position.append(link);
    } else {
      position.textContent = "Posició no disponible";
    }
    const place = document.createElement("td");
    place.textContent = record.place || `Topònim no disponible · ${record.country}`;
    row.append(km, moment, day, position, place);
    return row;
  });
  document.getElementById("distance-milestones-body").replaceChildren(...rows);
}

function renderDetails() {
  const geographic = document.getElementById("geographic-list");
  const geographicItems = Object.entries(cardinalLabels).map(([key, [, label]]) => {
    const record = stats.geographic_extremes[key];
    const mainValue = key === "north" || key === "south"
      ? `${Math.abs(record.lat).toLocaleString("ca-ES", { minimumFractionDigits: 5, maximumFractionDigits: 5 })}° ${record.lat >= 0 ? "N" : "S"}`
      : `${Math.abs(record.lon).toLocaleString("ca-ES", { minimumFractionDigits: 5, maximumFractionDigits: 5 })}° ${record.lon >= 0 ? "E" : "O"}`;
    return datedDetailItem(label, mainValue, record, formatDate(record.date), `${record.place} · ${coordinatesPrecise(record)}`);
  });
  geographic.replaceChildren(...geographicItems);

  const temperature = document.getElementById("temperature-list");
  const temperatureItems = [];
  for (const event of stats.temperature.max_episodes) {
    temperatureItems.push(datedDetailItem("Màxima", `${number0.format(stats.temperature.max)} °C`, event, localInterval(event), `${event.place} · ${coordinatesPrecise(event)}`));
  }
  temperature.replaceChildren(...temperatureItems);

  const heart = document.getElementById("heart-list");
  const heartItems = [
    datedDetailItem("Màxima", `${number0.format(stats.heart_rate.max.value)} bpm`, stats.heart_rate.max, formatLocal(stats.heart_rate.max.local_time, true), `${stats.heart_rate.max.place} · ${coordinatesPrecise(stats.heart_rate.max)}`),
    datedDetailItem("Mínima", `${number0.format(stats.heart_rate.min.value)} bpm`, stats.heart_rate.min, formatLocal(stats.heart_rate.min.local_time, true), `${stats.heart_rate.min.place} · ${coordinatesPrecise(stats.heart_rate.min)}`),
    detailItem("Mitjana del sensor", `${number0.format(stats.heart_rate.average)} bpm`, "lectures vàlides del rastre"),
  ];
  heart.replaceChildren(...heartItems);

  const trace = document.getElementById("digital-list");
  trace.replaceChildren(
    detailItem("Posicions GPS", number0.format(stats.digital_trace.gps_points), `${number0.format(stats.summary.tracks)} tracks públics`),
    detailItem("Mostreig continu estimat", `${number0.format(stats.digital_trace.sampled_hours)} h`, `interval típic de ${number1.format(stats.digital_trace.typical_interval_seconds)} s`),
    detailItem("Període cobert", `${number0.format(stats.summary.natural_days)} dies`, `${formatDate(stats.summary.first_date)} — ${formatDate(stats.summary.last_date)}`),
  );
}

function renderCountries() {
  const maximum = Math.max(...stats.countries.map(item => item.km));
  const items = stats.countries.map(item => {
    const averageSpeed = item.average_speed_kmh == null ? "—" : `${number1.format(item.average_speed_kmh)} km/h`;
    const averageStage = item.average_stage_km == null ? "—" : `${number1.format(item.average_stage_km)} km`;
    const elevationGain = item.elevation_gain_m == null ? "—" : `≈${number0.format(item.elevation_gain_m)} m`;
    const row = document.createElement("tr");
    row.innerHTML = `
      <th class="country-name" scope="row">${item.name}</th>
      <td class="country-value">${number0.format(item.natural_days)}</td>
      <td class="country-value">${number0.format(item.stages)}</td>
      <td class="country-bar-cell"><div class="country-bar" aria-hidden="true"><span style="width:${(item.km / maximum * 100).toFixed(2)}%"></span></div></td>
      <td class="country-value">${number1.format(item.km)} km</td>
      <td class="country-value">${averageSpeed}</td>
      <td class="country-value">${averageStage}</td>
      <td class="country-value">${elevationGain}</td>`;
    return row;
  });
  document.getElementById("country-list").replaceChildren(...items);
}

function showTooltip(tooltip, container, x, y, text) {
  tooltip.textContent = text;
  tooltip.style.visibility = "visible";
  tooltip.setAttribute("aria-hidden", "false");
  const left = Math.max(8, Math.min(container.clientWidth - tooltip.offsetWidth - 8, x - tooltip.offsetWidth / 2));
  const top = Math.max(8, y - tooltip.offsetHeight - 12);
  tooltip.style.left = `${left}px`;
  tooltip.style.top = `${top}px`;
}

function hideTooltip(tooltip) {
  tooltip.style.visibility = "hidden";
  tooltip.setAttribute("aria-hidden", "true");
}

function renderMap() {
  const element = document.getElementById("route-map");
  const container = element.closest(".map-wrap");
  const tooltip = document.getElementById("map-tooltip");
  const width = Math.max(320, Math.round(element.clientWidth));
  const height = width < 600 ? 330 : 440;
  const svg = d3.select(element).attr("viewBox", `0 0 ${width} ${height}`);
  svg.selectAll(":scope > :not(title):not(desc)").remove();

  const routeSegments = stats.route_segments?.length ? stats.route_segments : [stats.route];
  const detailSegments = stats.route_detail_segments?.length ? stats.route_detail_segments : routeSegments;
  const lineFeature = { type: "Feature", geometry: { type: "MultiLineString", coordinates: routeSegments } };
  const detailFeature = { type: "Feature", geometry: { type: "MultiLineString", coordinates: detailSegments } };
  const projection = d3.geoMercator().fitExtent([[28, 28], [width - 28, height - 30]], lineFeature);
  const path = d3.geoPath(projection);
  const countries = feature(world, world.objects.features).features;
  const territoryCoordinates = stats.countries
    .filter(item => Number.isFinite(item.map_lon) && Number.isFinite(item.map_lat))
    .map(item => [item.map_lon, item.map_lat]);
  const visitedCountries = new Set(countries.filter(country =>
    territoryCoordinates.some(coordinate => d3.geoContains(country, coordinate))
  ));
  const viewport = svg.append("g").attr("class", "map-viewport");
  viewport.selectAll("path.map-country").data(countries).join("path")
    .attr("class", country => visitedCountries.has(country) ? "map-country map-country-visited" : "map-country")
    .attr("d", path);
  const overviewPath = viewport.append("path").datum(lineFeature).attr("class", "map-route map-route-overview").attr("d", path);
  const detailPath = viewport.append("path").datum(detailFeature).attr("class", "map-route map-route-detail").attr("d", path);
  if (stats.route_gaps?.length) {
    const gapFeature = {
      type: "Feature",
      geometry: {
        type: "MultiLineString",
        coordinates: stats.route_gaps.map(gap => [gap.from, gap.to]),
      },
    };
    viewport.append("path").datum(gapFeature).attr("class", "map-route-gap").attr("d", path);
  }

  const markers = Object.entries(cardinalLabels).map(([key, [short, label]]) => {
    const record = stats.geographic_extremes[key];
    return {
      kind: "extreme",
      label: short,
      coordinates: [record.lon, record.lat],
      tooltip: `${label} · ${formatDate(record.date)} · ${record.place} · ${coordinatesPrecise(record)}`,
    };
  });
  for (const event of stats.temperature.max_episodes) {
    markers.push({
      kind: "temperature",
      label: `${number0.format(stats.temperature.max)}°`,
      coordinates: [event.lon, event.lat],
      tooltip: `Màxima · ${number0.format(stats.temperature.max)} °C · ${localInterval(event)} · ${event.place}`,
    });
  }

  let currentTransform = d3.zoomIdentity;
  const overlayLayer = svg.append("g").attr("class", "map-overlays");
  const diamond = d3.symbol().type(d3.symbolDiamond).size(68);
  const groups = overlayLayer.selectAll("g.map-marker").data(markers).join("g")
    .attr("class", "map-marker")
    .attr("aria-label", item => item.tooltip)
    .on("mouseenter", function (event, item) {
      const [x, y] = currentTransform.apply(projection(item.coordinates));
      const rect = element.getBoundingClientRect();
      showTooltip(tooltip, container, x * rect.width / width, y * rect.height / height, item.tooltip);
    })
    .on("mouseleave", () => hideTooltip(tooltip));

  groups.filter(item => item.kind === "extreme")
    .append("path")
    .attr("class", "map-extreme")
    .attr("d", diamond);
  groups.filter(item => item.kind === "temperature")
    .append("circle")
    .attr("class", "map-temperature")
    .attr("r", 6);
  groups.append("text")
    .attr("class", "map-marker-label")
    .attr("text-anchor", "middle")
    .attr("y", item => item.kind === "temperature" ? -10 : -9)
    .text(item => item.label);

  const endpoints = [
    { kind: "start", coordinates: routeSegments[0][0], label: "Barcelona" },
    {
      kind: "end",
      coordinates: routeSegments.at(-1).at(-1),
      label: `${stats.countries.at(-1).name} · ${number1.format(stats.summary.total_km)} km`,
    },
  ];
  const endpointGroups = overlayLayer.selectAll("g.map-endpoint").data(endpoints).join("g").attr("class", "map-endpoint");
  endpointGroups.append("circle")
    .attr("class", item => item.kind === "start" ? "map-start" : "map-end")
    .attr("r", item => item.kind === "start" ? 5 : 6);
  endpointGroups.append("text")
    .attr("class", "map-label")
    .attr("text-anchor", item => item.kind === "start" ? "start" : "end")
    .attr("x", item => item.kind === "start" ? 9 : -9)
    .attr("y", -10)
    .text(item => item.label);

  const placeLabels = [
    ...stats.countries
      .filter(item => Number.isFinite(item.map_lon) && Number.isFinite(item.map_lat))
      .map(item => ({
        kind: "territory",
        label: item.name,
        coordinates: [item.map_lon, item.map_lat],
        minScale: 1,
        priority: 0,
      })),
    ...(stats.map_cities || [])
      .filter(item => item.name !== "Barcelona")
      .map(item => ({
        kind: "city",
        label: item.name,
        coordinates: [item.lon, item.lat],
        minScale: item.min_scale,
        priority: 1,
        population: item.population,
      })),
  ].sort((left, right) => left.priority - right.priority
    || left.minScale - right.minScale
    || (right.population || 0) - (left.population || 0));
  const placeLabelGroups = overlayLayer.selectAll("g.map-place-label").data(placeLabels).join("g")
    .attr("class", item => `map-place-label map-${item.kind}-label`)
    .attr("aria-hidden", "true");
  placeLabelGroups.append("text").attr("text-anchor", "middle").text(item => item.label);

  const zoomLevel = document.getElementById("map-zoom-level");
  function positionPlaceLabels() {
    const occupied = [];
    for (const item of markers) {
      const [x, y] = currentTransform.apply(projection(item.coordinates));
      const markerWidth = Math.max(18, item.label.length * 7 + 8);
      occupied.push({ left: x - markerWidth / 2, right: x + markerWidth / 2, top: y - 25, bottom: y + 8 });
    }
    for (const item of endpoints) {
      const [x, y] = currentTransform.apply(projection(item.coordinates));
      const endpointWidth = item.label.length * 6.7 + 14;
      occupied.push(item.kind === "start"
        ? { left: x - 7, right: x + endpointWidth, top: y - 24, bottom: y + 8 }
        : { left: x - endpointWidth, right: x + 7, top: y - 24, bottom: y + 8 });
    }
    placeLabelGroups.each(function (item) {
      const group = d3.select(this);
      if (currentTransform.k < item.minScale) {
        group.style("display", "none");
        return;
      }
      const [x, projectedY] = currentTransform.apply(projection(item.coordinates));
      const y = projectedY + (item.kind === "territory" ? -12 : 12);
      const fontSize = item.kind === "territory" ? 11 : 10;
      const labelWidth = item.label.length * fontSize * .58 + 8;
      const labelHeight = fontSize + 6;
      const box = {
        left: x - labelWidth / 2,
        right: x + labelWidth / 2,
        top: y - labelHeight / 2,
        bottom: y + labelHeight / 2,
      };
      const inside = box.left >= 4 && box.right <= width - 4 && box.top >= 4 && box.bottom <= height - 4;
      const overlaps = occupied.some(other => !(
        box.right + 5 < other.left || box.left - 5 > other.right
        || box.bottom + 4 < other.top || box.top - 4 > other.bottom
      ));
      if (!inside || overlaps) {
        group.style("display", "none");
        return;
      }
      group.style("display", null).attr("transform", `translate(${x},${y})`);
      occupied.push(box);
    });
  }

  function positionOverlays() {
    groups.attr("transform", item => {
      const [x, y] = currentTransform.apply(projection(item.coordinates));
      return `translate(${x},${y})`;
    });
    endpointGroups.attr("transform", item => {
      const [x, y] = currentTransform.apply(projection(item.coordinates));
      return `translate(${x},${y})`;
    });
    positionPlaceLabels();
  }

  function zoomed(event) {
    currentTransform = event.transform;
    viewport.attr("transform", currentTransform);
    const detailed = currentTransform.k >= 2;
    overviewPath.classed("is-hidden", detailed);
    detailPath.classed("is-visible", detailed);
    positionOverlays();
    hideTooltip(tooltip);
    zoomLevel.value = `${currentTransform.k.toLocaleString("ca-ES", { maximumFractionDigits: 1 })}×`;
  }

  const zoom = d3.zoom()
    .scaleExtent([1, 32])
    .extent([[0, 0], [width, height]])
    .translateExtent([[0, 0], [width, height]])
    .on("zoom", zoomed);
  svg.call(zoom);
  positionOverlays();

  const animateZoom = (action, ...args) => svg.transition().duration(220).call(action, ...args);
  document.getElementById("map-zoom-in").onclick = () => animateZoom(zoom.scaleBy.bind(zoom), 1.6);
  document.getElementById("map-zoom-out").onclick = () => animateZoom(zoom.scaleBy.bind(zoom), 1 / 1.6);
  document.getElementById("map-reset").onclick = () => animateZoom(zoom.transform.bind(zoom), d3.zoomIdentity);
  element.onkeydown = event => {
    const actions = {
      "+": () => animateZoom(zoom.scaleBy.bind(zoom), 1.6),
      "=": () => animateZoom(zoom.scaleBy.bind(zoom), 1.6),
      "-": () => animateZoom(zoom.scaleBy.bind(zoom), 1 / 1.6),
      Home: () => animateZoom(zoom.transform.bind(zoom), d3.zoomIdentity),
      ArrowLeft: () => animateZoom(zoom.translateBy.bind(zoom), 40 / currentTransform.k, 0),
      ArrowRight: () => animateZoom(zoom.translateBy.bind(zoom), -40 / currentTransform.k, 0),
      ArrowUp: () => animateZoom(zoom.translateBy.bind(zoom), 0, 40 / currentTransform.k),
      ArrowDown: () => animateZoom(zoom.translateBy.bind(zoom), 0, -40 / currentTransform.k),
    };
    if (!actions[event.key]) return;
    event.preventDefault();
    actions[event.key]();
  };
}

function renderCumulative() {
  const element = document.getElementById("cumulative-chart");
  const width = Math.max(320, Math.round(element.clientWidth));
  const height = width < 520 ? 300 : 310;
  const margin = width < 520 ? { top: 24, right: 14, bottom: 42, left: 44 } : { top: 24, right: 22, bottom: 42, left: 58 };
  const svg = d3.select(element).attr("viewBox", `0 0 ${width} ${height}`);
  svg.selectAll("*").remove();
  const data = stats.calendar.map(item => ({ ...item, date: new Date(`${item.date}T00:00:00Z`) }));
  const x = d3.scaleUtc().domain(d3.extent(data, item => item.date)).range([margin.left, width - margin.right]);
  const y = d3.scaleLinear().domain([0, d3.max(data, item => item.cumulative)]).nice().range([height - margin.bottom, margin.top]);
  svg.append("g").attr("class", "grid").attr("transform", `translate(${margin.left},0)`)
    .call(d3.axisLeft(y).ticks(5).tickSize(-(width - margin.left - margin.right)).tickFormat(""));
  svg.append("path").datum(data).attr("class", "distance-area")
    .attr("d", d3.area().x(item => x(item.date)).y0(y(0)).y1(item => y(item.cumulative)).curve(d3.curveMonotoneX));
  svg.append("path").datum(data).attr("class", "distance-line")
    .attr("d", d3.line().x(item => x(item.date)).y(item => y(item.cumulative)).curve(d3.curveMonotoneX));
  svg.append("g").attr("class", "axis").attr("transform", `translate(0,${height - margin.bottom})`)
    .call(d3.axisBottom(x).ticks(width < 520 ? 4 : 7).tickFormat(d3.utcFormat("%b")));
  svg.append("g").attr("class", "axis").attr("transform", `translate(${margin.left},0)`)
    .call(d3.axisLeft(y).ticks(5));
  const last = data.at(-1);
  svg.append("circle").attr("class", "map-end").attr("cx", x(last.date)).attr("cy", y(last.cumulative)).attr("r", 5);
  svg.append("text").attr("class", "chart-label").attr("text-anchor", "end")
    .attr("x", width - margin.right).attr("y", y(last.cumulative) - 10).text(`${number1.format(last.cumulative)} km`);
}

function renderMonthly() {
  const element = document.getElementById("monthly-chart");
  const months = [...stats.months].sort((a, b) => a.key.localeCompare(b.key));
  // Keep all months readable as the journey grows, including on narrow screens.
  element.parentElement.style.overflowX = "auto";
  element.style.minWidth = "0";
  const width = Math.max(300, Math.round(element.clientWidth), 56 + months.length * 42);
  element.style.minWidth = `${width}px`;
  const height = 310;
  const margin = { top: 30, right: 10, bottom: 56, left: 46 };
  const svg = d3.select(element).attr("viewBox", `0 0 ${width} ${height}`);
  svg.selectAll("*").remove();
  const labels = new Map(months.map(item => [item.key, item.label]));
  const x = d3.scaleBand().domain(months.map(item => item.key)).range([margin.left, width - margin.right]).padding(.27);
  const y = d3.scaleLinear().domain([0, (d3.max(months, item => item.km) || 1) * 1.12]).nice().range([height - margin.bottom, margin.top]);
  svg.append("g").attr("class", "grid").attr("transform", `translate(${margin.left},0)`)
    .call(d3.axisLeft(y).ticks(4).tickSize(-(width - margin.left - margin.right)).tickFormat(""));
  svg.selectAll("rect.month-bar").data(months, item => item.key).join("rect").attr("class", "month-bar")
    .attr("x", item => x(item.key)).attr("y", item => y(item.km)).attr("width", x.bandwidth()).attr("height", item => y(0) - y(item.km))
    .append("title").text(item => `${item.label} ${item.key.slice(0, 4)}: ${number0.format(item.km)} km`);
  svg.selectAll("text.month-value").data(months, item => item.key).join("text").attr("class", "chart-label month-value")
    .attr("text-anchor", "middle").attr("x", item => x(item.key) + x.bandwidth() / 2).attr("y", item => y(item.km) - 7)
    .text(item => number0.format(item.km));
  const monthAxis = svg.append("g").attr("class", "axis").attr("transform", `translate(0,${height - margin.bottom})`)
    .call(d3.axisBottom(x).tickSize(0).tickPadding(10).tickFormat(key => labels.get(key)));
  monthAxis.selectAll(".tick text").append("tspan")
    .attr("x", 0).attr("dy", "1.2em").text(key => key.slice(0, 4));
  svg.append("g").attr("class", "axis").attr("transform", `translate(${margin.left},0)`)
    .call(d3.axisLeft(y).ticks(4));
}

function renderAerobic() {
  const aerobic = stats.aerobic_evolution;
  const section = document.getElementById("eficiencia");
  const navLink = document.querySelector('a[href="#eficiencia"]');
  if (!aerobic?.series?.length) {
    section.hidden = true;
    navLink.hidden = true;
    return;
  }

  section.hidden = false;
  navLink.hidden = false;
  const current = aerobic.current;
  const difference = current.index - 100;
  const differenceLabel = `${difference >= 0 ? "+" : ""}${number1.format(difference)}% respecte del període de referència`;
  setText("aerobic-index", number1.format(current.index));
  setText("aerobic-index-context", differenceLabel);
  setText("aerobic-heart-rate", `${number1.format(current.adjusted_heart_rate_bpm)} bpm`);
  setText(
    "aerobic-heart-rate-context",
    `${number1.format(aerobic.baseline.adjusted_heart_rate_bpm)} bpm al període de referència`,
  );
  setText("aerobic-hours", `${number1.format(aerobic.coverage.valid_hours)} h`);
  setText(
    "aerobic-hours-context",
    `${number0.format(aerobic.coverage.valid_windows)} finestres vàlides de ${aerobic.method.window_minutes} min`,
  );
  const element = document.getElementById("aerobic-chart");
  const width = Math.max(320, Math.round(element.clientWidth));
  const compact = width < 520;
  const height = compact ? 330 : 340;
  const margin = compact ? { top: 64, right: 18, bottom: 44, left: 44 } : { top: 60, right: 62, bottom: 44, left: 58 };
  const plotBottom = height - margin.bottom;
  const svg = d3.select(element).attr("viewBox", `0 0 ${width} ${height}`);
  svg.selectAll("*").remove();
  const data = aerobic.series.map(item => ({ ...item, dateValue: new Date(`${item.date}T00:00:00Z`) }));
  const x = d3.scaleUtc().domain(d3.extent(data, item => item.dateValue)).range([margin.left, width - margin.right]);
  const extent = d3.extent(data, item => item.index);
  const padding = Math.max(1.5, (extent[1] - extent[0]) * .18);
  const y = d3.scaleLinear()
    .domain([Math.min(100, extent[0]) - padding, Math.max(100, extent[1]) + padding])
    .nice()
    .range([plotBottom, margin.top]);

  const timeline = (stats.territory_timeline || [])
    .map(item => ({ ...item, dateValue: new Date(`${item.date}T00:00:00Z`) }))
    .sort((left, right) => left.dateValue - right.dateValue);
  const [domainStart, domainEnd] = x.domain();
  const dayMilliseconds = 24 * 60 * 60 * 1000;
  const calendar = stats.calendar || [];
  const highlightedRestDates = new Set();
  let restRun = [];
  const closeRestRun = () => {
    if (restRun.length > 3) restRun.forEach(date => highlightedRestDates.add(date));
    restRun = [];
  };
  for (const item of calendar) {
    if (Number(item.km) === 0) {
      restRun.push(item.date);
    } else {
      closeRestRun();
    }
  }
  closeRestRun();
  const activitySegments = [];
  for (const item of calendar) {
    const dayCenter = new Date(`${item.date}T00:00:00Z`).getTime();
    const start = Math.max(domainStart.getTime(), dayCenter - dayMilliseconds / 2);
    const end = Math.min(domainEnd.getTime(), dayCenter + dayMilliseconds / 2);
    if (end <= start) continue;
    const walking = !highlightedRestDates.has(item.date);
    const previous = activitySegments.at(-1);
    if (previous?.walking === walking && previous.end === start) {
      previous.end = end;
    } else {
      activitySegments.push({ start, end, walking });
    }
  }
  const activityByDate = new Map(calendar.map(item => [item.date, !highlightedRestDates.has(item.date)]));
  const gradientRange = domainEnd.getTime() - domainStart.getTime();
  const defs = svg.append("defs");
  const addActivityGradient = (id, walkingClass, restingClass) => {
    const gradient = defs.append("linearGradient")
      .attr("id", id)
      .attr("x1", "0%")
      .attr("x2", "100%")
      .attr("y1", "0%")
      .attr("y2", "0%");
    for (const segment of activitySegments) {
      const className = segment.walking ? walkingClass : restingClass;
      gradient.append("stop")
        .attr("class", className)
        .attr("offset", `${(segment.start - domainStart.getTime()) / gradientRange * 100}%`);
      gradient.append("stop")
        .attr("class", className)
        .attr("offset", `${(segment.end - domainStart.getTime()) / gradientRange * 100}%`);
    }
  };
  addActivityGradient("aerobic-area-gradient", "aerobic-area-walk-stop", "aerobic-area-rest-stop");
  addActivityGradient("aerobic-line-gradient", "aerobic-line-walk-stop", "aerobic-line-rest-stop");
  const activeAtStart = timeline.filter(item => item.dateValue <= domainStart).at(-1);
  const visibleTerritories = [
    ...(activeAtStart ? [{ ...activeAtStart, dateValue: domainStart, boundary: false }] : []),
    ...timeline
      .filter(item => item.dateValue > domainStart && item.dateValue <= domainEnd)
      .map(item => ({ ...item, boundary: true })),
  ];

  svg.append("g").attr("class", "grid").attr("transform", `translate(${margin.left},0)`)
    .call(d3.axisLeft(y).ticks(5).tickSize(-(width - margin.left - margin.right)).tickFormat(""));
  svg.append("line").attr("class", "aerobic-baseline")
    .attr("x1", margin.left).attr("x2", width - margin.right).attr("y1", y(100)).attr("y2", y(100));
  svg.append("path").datum(data).attr("class", "aerobic-area")
    .attr("d", d3.area().x(item => x(item.dateValue)).y0(y(100)).y1(item => y(item.index)).curve(d3.curveMonotoneX));
  svg.selectAll("line.territory-change").data(visibleTerritories.filter(item => item.boundary)).join("line")
    .attr("class", "territory-change")
    .attr("x1", item => x(item.dateValue)).attr("x2", item => x(item.dateValue))
    .attr("y1", margin.top).attr("y2", plotBottom)
    .append("title")
    .text(item => `Entrada a ${item.name} · ${formatDate(item.date)}`);
  svg.append("path").datum(data).attr("class", "aerobic-line")
    .attr("d", d3.line().x(item => x(item.dateValue)).y(item => y(item.index)).curve(d3.curveMonotoneX));
  svg.selectAll("circle.aerobic-point").data(data).join("circle")
    .attr("class", item => `aerobic-point${activityByDate.get(item.date) === false ? " is-resting" : ""}`)
    .attr("cx", item => x(item.dateValue)).attr("cy", item => y(item.index)).attr("r", 3)
    .append("title")
    .text(item => `${formatDate(item.date)} · índex ${number1.format(item.index)} · ${number1.format(item.adjusted_heart_rate_bpm)} bpm ajustades${activityByDate.get(item.date) === false ? " · descans de més de 3 dies" : ""}`);
  svg.append("g").attr("class", "axis").attr("transform", `translate(0,${height - margin.bottom})`)
    .call(d3.axisBottom(x).ticks(compact ? 4 : 7).tickPadding(10).tickFormat(value => formatDate(value.toISOString(), true)));
  svg.append("g").attr("class", "axis").attr("transform", `translate(${margin.left},0)`)
    .call(d3.axisLeft(y).ticks(5));
  const territoryFontSize = compact ? 9 : 10;
  const rightEdge = width - margin.right;
  const nearRightEdge = item => x(item.dateValue) > rightEdge - (compact ? 30 : 44);
  const closeTerritorySides = new Map();
  const closeTerritoryThreshold = compact ? 24 : 32;
  for (let index = 0; index < visibleTerritories.length - 1; index += 1) {
    const current = visibleTerritories[index];
    const next = visibleTerritories[index + 1];
    if (x(next.dateValue) - x(current.dateValue) >= closeTerritoryThreshold) continue;
    closeTerritorySides.set(current, -1);
    closeTerritorySides.set(next, 1);
    index += 1;
  }
  const territoryIntervals = [];
  const territoryLabels = visibleTerritories.map(item => {
    const closeSide = closeTerritorySides.get(item) || 0;
    const anchorEnd = closeSide < 0 || (closeSide === 0 && nearRightEdge(item));
    const labelOffset = closeSide === 0 ? (anchorEnd ? -4 : 4) : closeSide * 8;
    const labelX = x(item.dateValue) + labelOffset;
    const estimatedWidth = Array.from(item.name).length * territoryFontSize * .58;
    const angle = anchorEnd ? 35 : -35;
    const projectedWidth = estimatedWidth * Math.cos(Math.abs(angle) * Math.PI / 180)
      + territoryFontSize * Math.sin(Math.abs(angle) * Math.PI / 180);
    const interval = anchorEnd ? [labelX - projectedWidth, labelX] : [labelX, labelX + projectedWidth];
    if (compact && !territoryIntervals.every(([left, right]) => interval[1] + 2 < left || interval[0] - 2 > right)) return null;
    territoryIntervals.push(interval);
    return { ...item, anchorEnd, labelX, angle, connector: closeSide !== 0 };
  }).filter(Boolean);
  const territoryLabelY = margin.top - 8;
  svg.selectAll("line.territory-leader").data(territoryLabels.filter(item => item.connector)).join("line")
    .attr("class", "territory-leader")
    .attr("x1", item => x(item.dateValue)).attr("y1", margin.top)
    .attr("x2", item => item.labelX).attr("y2", territoryLabelY);
  svg.selectAll("text.territory-label").data(territoryLabels).join("text")
    .attr("class", "territory-label")
    .attr("text-anchor", item => item.anchorEnd ? "end" : "start")
    .attr("x", item => item.labelX)
    .attr("y", territoryLabelY)
    .attr("transform", item => `rotate(${item.angle} ${item.labelX} ${territoryLabelY})`)
    .style("font-size", `${territoryFontSize}px`)
    .text(item => item.name)
    .append("title")
    .text(item => `${item.name} · ${formatDate(item.date)}`);
  svg.append("text").attr("class", "chart-note").attr("x", margin.left + 7).attr("y", y(100) + 16).text("Referència · 100");
  const last = data.at(-1);
  svg.append("circle").attr("class", "aerobic-current").attr("cx", x(last.dateValue)).attr("cy", y(last.index)).attr("r", 5);
  svg.append("text").attr("class", "chart-label").attr("text-anchor", "end")
    .attr("x", width - margin.right).attr("y", y(last.index) - 11).text(number1.format(last.index));
}

function renderVisuals() {
  renderMap();
  renderCumulative();
  renderMonthly();
  renderAerobic();
}

function renderAll() {
  renderTextContent();
  renderMilestones();
  renderDistanceMilestones();
  renderDetails();
  renderCountries();
  renderVisuals();
}

function showError(error) {
  const main = document.querySelector("main");
  main.innerHTML = `<p class="error-message">No s’han pogut carregar les dades. Torna-ho a provar d’aquí a uns instants.</p>`;
  setText("update-status", "No s’han pogut carregar les dades");
  console.error(error);
}

try {
  const response = await fetch("data/stats.json", { cache: "no-store" });
  if (!response.ok) throw new Error(`Error de dades: ${response.status}`);
  stats = await response.json();
  renderAll();
  document.documentElement.dataset.appState = "ready";
  try {
    sessionStorage.removeItem("volta-mon-peu:recovery-reload");
  } catch {}
  const currentUrl = new URL(window.location.href);
  if (currentUrl.searchParams.has("_fresh")) {
    currentUrl.searchParams.delete("_fresh");
    window.history.replaceState(null, "", currentUrl.toString());
  }
  let resizeTimer;
  window.addEventListener("resize", () => {
    window.clearTimeout(resizeTimer);
    resizeTimer = window.setTimeout(renderVisuals, 120);
  });
} catch (error) {
  document.documentElement.dataset.appState = "error";
  showError(error);
}
