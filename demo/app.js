"use strict";

const byId = (id) => document.getElementById(id);
const methodNames = {
  hybrid: "Hybrid + reranking", bm25: "FTS5 BM25", jaccard: "Token Jaccard", exact: "Exact name",
};
const reasonLabels = {
  reference_method: "Reference ranking only. Switch to hybrid for a review decision.",
  no_candidates: "The ranker found no plausible concepts.",
  weak_lexical_evidence: "The first result has weak name evidence.",
  close_candidates: "The top candidates are too close to suggest a single mapping.",
  account_conflict: "The filing account differs from the account cited for the leading match.",
};
const featureNames = {
  lexical: "Lexical", account: "Account", schedule: "Schedule", bm25: "BM25",
  token_jaccard: "Token match", trigram_jaccard: "Trigram match", exact: "Exact", jaccard: "Jaccard",
};
const gapLabels = {
  no_explicit_account_hint: "No leading account hint",
  no_native_account_reference: "No native account reference",
  no_schedule_evidence: "Schedule match unavailable",
};

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function sourceLink(text, url) {
  const link = element("a", text);
  const parsed = new URL(url);
  if (parsed.protocol !== "https:") throw new Error("Unexpected citation scheme");
  link.href = parsed.href;
  return link;
}

function metric(label, value) {
  const pair = element("div");
  pair.append(element("dt", label), element("dd", value));
  return pair;
}

function candidateRow(candidate, index) {
  const item = element("li");
  const details = element("details");
  details.open = index === 0;
  const head = element("summary");
  head.append(element("span", String(index + 1), "score"),
    element("span", candidate.name, "name"), element("span", candidate.score.toFixed(3), "score"));
  details.append(head);
  const body = element("div", undefined, "details-body");
  const features = element("div", undefined, "features");
  for (const [key, value] of Object.entries(candidate.features)) {
    features.append(element("span", `${featureNames[key] ?? key} ${typeof value === "number" ? value.toFixed(3) : value}`, "feature"));
  }
  body.append(features);
  const evidence = candidate.evidence.occurrences[0];
  if (evidence) {
    const metadata = [evidence.location?.fields?.Schedule, evidence.account && `Account ${evidence.account}`].filter(Boolean);
    if (metadata.length) body.append(element("p", metadata.join(" · "), "evidence"));
    const citation = element("p", undefined, "evidence");
    citation.append(sourceLink("Taxonomy source", evidence.url), " ",
      element("code", evidence.location?.json_pointer ?? evidence.json_pointer));
    body.append(citation);
    const omitted = candidate.evidence.omitted_occurrences;
    if (omitted) body.append(element("p", `${omitted} other taxonomy occurrence${omitted === 1 ? "" : "s"} omitted`, "source"));
  } else {
    body.append(element("p", "Taxonomy occurrence unavailable.", "evidence"));
  }
  if (candidate.evidence_gaps.length) {
    body.append(element("p", candidate.evidence_gaps.map((gap) => gapLabels[gap] ?? gap).join(" · "), "source"));
  }
  details.append(body);
  item.append(details);
  return item;
}

function renderCase(recorded) {
  const example = recorded.examples[Number(byId("case").value)];
  const method = byId("method").value;
  const result = example.runs[method];
  const request = result.request;
  byId("literal").textContent = request.row_text;
  const input = byId("input-evidence");
  input.replaceChildren();
  if (result.input.citation) {
    input.append(element("p", `${request.legacy_schedule} · ${request.year} · row ${request.row_number}`),
      sourceLink(`PUDL crosswalk · CSV record ${result.input.citation.csv_record}`, result.input.citation.url));
  } else {
    input.append(element("p", "Illustrative query. No legacy source row."));
  }
  const metrics = [metric("Recorded MCP latency", `${result.latency_ms.toFixed(2)} ms`)];
  if (result.candidate_count !== null) metrics.push(metric("Candidates considered", result.candidate_count));
  metrics.push(metric("Results returned", result.candidates.length));
  byId("query-metrics").replaceChildren(...metrics);
  byId("decision").classList.toggle("review", result.disposition !== "suggest");
  byId("decision").textContent = method !== "hybrid" ? "Reference ranking"
    : result.disposition === "suggest" ? "Suggested match" : "Needs review";
  byId("explanation").textContent = result.reasons.length
    ? result.reasons.map((reason) => reasonLabels[reason] ?? reason).join(" ")
    : "The leading candidate clears the score and margin thresholds. Open a result to inspect its evidence.";
  byId("candidates").replaceChildren(...result.candidates.map(candidateRow));
  byId("empty").hidden = Boolean(result.candidates.length);
  byId("lookup").textContent = method === "hybrid" ? "SQLite lookup and rerank" : methodNames[method];
  byId("request").textContent = JSON.stringify({tool: "suggest", arguments: request}, null, 2);
  const response = {disposition: result.disposition, reasons: result.reasons, candidates: result.candidates};
  byId("response").textContent = JSON.stringify(response, null, 2);
  byId("explain-call").hidden = !result.explain;
  byId("explain-response").textContent = result.explain ? JSON.stringify(result.explain, null, 2) : "";
}

function renderBenchmark(quality, systems, counts) {
  for (const [method, label] of Object.entries(methodNames)) {
    const row = element("tr");
    const head = element("th", label);
    head.scope = "row";
    const results = quality.methods[method].recall;
    row.append(head, element("td", `${(results["1"] * 100).toFixed(1)}%`),
      element("td", `${(results["5"] * 100).toFixed(1)}%`),
      element("td", `${systems.local_service[method]["1"].p95_ms.toFixed(2)} ms`));
    byId("metrics").append(row);
  }
  const judged = quality.methods.hybrid.queries;
  const balance = quality.families.f1_bal_sheet_cr.hybrid.queries;
  byId("benchmark-note").textContent = `Recorded Phase 3 results on Apple M1 Pro. Of ${judged} judged rows, ${balance} came from balance-sheet schedules.`;
  byId("dataset").textContent = `${counts.legacy_row.toLocaleString()} legacy rows · ${counts.concept.toLocaleString()} concepts · ${counts.concept_location.toLocaleString()} form locations`;
}

function renderTools(recorded) {
  for (const tool of recorded.tools) {
    const panel = element("details");
    panel.append(element("summary", `${tool.name} input schema`),
      element("p", tool.description), element("pre", JSON.stringify(tool.schema, null, 2)));
    byId("tools").append(panel);
  }
}

async function fetchJson(name) {
  const response = await fetch(name);
  if (!response.ok) throw new Error(`Unable to load ${name}`);
  return response.json();
}

async function start() {
  try {
    const [recorded, quality, systems] = await Promise.all([
      fetchJson("recorded.json"), fetchJson("quality.json"), fetchJson("systems.json"),
    ]);
    if (recorded.snapshot !== quality.snapshot || recorded.snapshot !== systems.snapshot) {
      throw new Error("Recorded data comes from different snapshots");
    }
    const snapshot = byId("snapshot");
    snapshot.textContent = `· Snapshot ${recorded.snapshot.slice(0, 12)}`;
    snapshot.title = recorded.snapshot;
    recorded.examples.forEach((example, index) => {
      const option = element("option", example.title);
      option.value = index;
      byId("case").append(option);
    });
    renderCase(recorded);
    renderBenchmark(quality, systems, recorded.counts);
    renderTools(recorded);
    for (const select of [byId("case"), byId("method")]) {
      select.addEventListener("change", () => renderCase(recorded));
    }
    byId("load").hidden = true;
    byId("review").hidden = false;
  } catch {
    byId("load").textContent = "Recorded results could not load. Reload this page or run the local walkthrough from the repository.";
  }
}
start();
