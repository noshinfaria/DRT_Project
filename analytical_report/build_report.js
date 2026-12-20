// Builds the route 302 analytical report (.docx). Usage: node build_report.js <projectDir>
const fs = require("fs");
const path = require("path");
const {
  Document, Packer, Paragraph, TextRun, ImageRun, Table, TableRow, TableCell,
  AlignmentType, HeadingLevel, WidthType, ShadingType, BorderStyle, PageBreak,
  Footer, PageNumber, LevelFormat, TableLayoutType,
} = require("docx");

const PROJ = process.argv[2];
const FIG = (f) => fs.readFileSync(path.join(PROJ, "figures", f));
const FONT = "Times New Roman";
let words = 0;          // body word count (sections 1-11 prose + exec summary)
let counting = false;

// --- inline markup: **bold**, *italic* ---
function runs(text, base = {}) {
  const out = [];
  const re = /(\*\*[^*]+\*\*|\*[^*]+\*)/g;
  let last = 0, m;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(new TextRun({ text: text.slice(last, m.index), ...base }));
    const t = m[0];
    if (t.startsWith("**")) out.push(new TextRun({ ...base, text: t.slice(2, -2), bold: true }));
    else out.push(new TextRun({ ...base, text: t.slice(1, -1), italics: true }));
    last = m.index + t.length;
  }
  if (last < text.length) out.push(new TextRun({ text: text.slice(last), ...base }));
  return out;
}
const count = (t) => { if (counting) words += t.replace(/\*/g, "").split(/\s+/).filter(Boolean).length; };
const P = (text, opts = {}) => { count(text); return new Paragraph({ children: runs(text), spacing: { after: 160, line: 276 }, alignment: AlignmentType.JUSTIFIED, ...opts }); };
const H1 = (t) => { count(t); return new Paragraph({ text: t, heading: HeadingLevel.HEADING_1 }); };
const H2 = (t) => { count(t); return new Paragraph({ text: t, heading: HeadingLevel.HEADING_2 }); };
const BUL = (t) => { count(t); return new Paragraph({ children: runs(t), numbering: { reference: "bul", level: 0 }, spacing: { after: 80, line: 276 } }); };
const NUM = (t) => { count(t); return new Paragraph({ children: runs(t), numbering: { reference: "num", level: 0 }, spacing: { after: 80, line: 276 } }); };

function figure(file, pxW, pxH, caption, widthIn = 6.0) {
  const w = Math.round(widthIn * 96), h = Math.round(w * pxH / pxW);
  return [
    new Paragraph({ alignment: AlignmentType.CENTER, keepNext: true, spacing: { before: 120, after: 60 },
      children: [new ImageRun({ type: "png", data: FIG(file), transformation: { width: w, height: h },
        altText: { title: caption, description: caption, name: file } })] }),
    new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 240 },
      children: runs(caption, { size: 20 }) }),
  ];
}

// --- tables ---
const border = { style: BorderStyle.SINGLE, size: 4, color: "999999" };
const borders = { top: border, bottom: border, left: border, right: border };
function table(caption, widths, rows, opts = {}) {
  const total = widths.reduce((a, b) => a + b, 0);
  const mk = (cells, head) => new TableRow({ tableHeader: head, cantSplit: true, children: cells.map((c, i) =>
    new TableCell({ width: { size: widths[i], type: WidthType.DXA }, borders,
      shading: head ? { type: ShadingType.CLEAR, color: "auto", fill: "D9E2F3" } : undefined,
      margins: { top: 60, bottom: 60, left: 100, right: 100 },
      children: [new Paragraph({ keepNext: true, keepLines: true, alignment: (i > 0 && opts.centerCols) ? AlignmentType.CENTER : AlignmentType.LEFT,
        children: runs(String(c), { size: 19, bold: head || undefined }) })] })) });
  return [
    new Paragraph({ alignment: AlignmentType.CENTER, keepNext: true, spacing: { before: 200, after: 80 },
      children: runs(caption, { size: 20, bold: true }) }),
    new Table({ width: { size: total, type: WidthType.DXA }, columnWidths: widths, layout: TableLayoutType.FIXED,
      rows: [mk(rows[0], true), ...rows.slice(1).map((r) => mk(r, false))] }),
    new Paragraph({ spacing: { after: 160 }, children: [] }),
  ];
}

// ================================================================ CONTENT ===
// cover colours: navy as in the headings, orange and blue as in the charts
const NAVY = "1F3864", ORANGE = "F47230", BLUE = "257DE0";
const NOB = { style: BorderStyle.NONE, size: 0, color: "FFFFFF" };
const NOBORDERS = { top: NOB, bottom: NOB, left: NOB, right: NOB, insideHorizontal: NOB, insideVertical: NOB };
const bannerLine = (text, opts, after) => new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after },
  children: [new TextRun({ text, font: FONT, ...opts })] });
const title = [
  new Paragraph({ spacing: { before: 1200, after: 0 }, children: [] }),
  new Table({ width: { size: 9360, type: WidthType.DXA }, columnWidths: [9360], borders: NOBORDERS,
    rows: [new TableRow({ children: [new TableCell({
      width: { size: 9360, type: WidthType.DXA }, borders: NOBORDERS,
      shading: { type: ShadingType.CLEAR, color: "auto", fill: NAVY },
      margins: { top: 640, bottom: 640, left: 480, right: 480 },
      children: [
        bannerLine("Improving Real-Time Arrival Predictions on Durham Region Transit Route 302", { size: 40, bold: true, color: "FFFFFF" }, 240),
        bannerLine("Analytical Report", { size: 28, color: "D9E2F3" }, 0),
      ] })] })] }),
  new Paragraph({ spacing: { before: 0, after: 1000 }, border: { top: { style: BorderStyle.SINGLE, size: 36, color: ORANGE, space: 0 } }, children: [] }),
  ...[
    ["Prepared for:", "Manager, Service Planning, Durham Region Transit"],
    ["Prepared by:", "Noshin Faria, Junior Data Analyst, Service Planning"],
    ["Date:", "December 2026"],
  ].map(([a, b]) => new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 120 },
    children: [new TextRun({ text: a + " ", bold: true, size: 24, color: NAVY }), new TextRun({ text: b, size: 24 })] })),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 1800, after: 160 },
    border: { top: { style: BorderStyle.SINGLE, size: 6, color: BLUE, space: 12 } }, indent: { left: 2880, right: 2880 }, children: [] }),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 0, after: 80 },
    children: [new TextRun({ text: "ENGR 5201G: Engineering Communications and Ethics, Analytical Report", size: 22, color: "555555" })] }),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 80 },
    children: [new TextRun({ text: "Noshin Faria | Student ID: 101072048", size: 22, color: "555555" })] }),
  new Paragraph({ alignment: AlignmentType.CENTER,
    children: [new TextRun({ text: "The organization and its data are real; the author’s role is fictional.", italics: true, size: 20, color: "555555" })] }),
  new Paragraph({ children: [new PageBreak()] }),
];

const body = [];
const add = (...xs) => xs.flat().forEach((x) => body.push(x));
counting = true;

add(H1("Executive Summary"),
  P("Riders on route 302 use arrival predictions to decide when to leave for their stop. Over 13 days of logged data (652 trips and 27,047 stop visits), buses ran a median of 3.3 minutes behind the timetable, and only 56% of stop visits were on time. DRT’s real-time feed is far more accurate than the timetable, but its error grows with the prediction range: for predictions of 20–30 minutes it averages 135 seconds, and 44% of them miss by more than two minutes."),
  P("This report compares three options against five weighted criteria: (A) retiming the route 302 schedule from observed running times, (B) an in-house correction model, and (C) a commercial prediction service. Across all predictions up to 30 minutes, B gives the larger weekday gain (6.3% against 3.9%), but only A helps on weekends and only A helps timetable users. However, A would roughly double the share of buses running early unless operators hold at timepoints. **I recommend a staged approach: Option A with a no-early-running rule at the next service change, then a weekday pilot of Option B if the evaluation shows a remaining bias.**"));

add(H1("1. Introduction"),
  H2("1.1 Background"),
  P("Durham Region Transit (DRT) publishes its schedules in the General Transit Feed Specification (GTFS) and its live predictions and vehicle positions in GTFS Realtime, the open formats that trip-planning apps read [1], [2]. For many riders the predicted arrival time on their phone is the service. When it is wrong, they either wait longer than promised or miss a bus they believed was minutes away. Liu and Miller [8] analysed a year of data from the bus system in Columbus, Ohio, and found that riders who timed their trips directly to app predictions waited about 12 minutes on average, roughly three times longer than riders who followed the printed schedule."),
  H2("1.2 Purpose and Scope"),
  P("This report defines the prediction-accuracy problem on route 302, evaluates three solutions against common criteria, and recommends one with an implementation plan. It covers one route and focuses on predictions made up to 30 minutes before arrival, the period in which riders decide when to leave. It is written for DRT service-planning management and uses only data that DRT already publishes."));

add(H1("2. Problem Definition"),
  P("**Buses run late, especially in the late afternoon.** Across all logged stop visits, 56.3% fell within an on-time window of one minute early to five minutes late; 36.7% were more than five minutes late and 7.0% more than one minute early. King County Metro uses a similar window (1.5 minutes early to 5.5 minutes late) and notes that there is no universal standard [3]. On weekdays, median lateness rises from about two minutes at midday to 6.5 minutes at 18:00 (Fig. 2)."),
  P("**The real-time feed is much better than the timetable, but it degrades with range.** A rider relying on the timetable alone faces an average error of 271–310 seconds. The feed’s mean absolute error (MAE) is 57 seconds for predictions of up to five minutes but rises to 135 seconds at 20–30 minutes, when 44% of predictions are off by more than two minutes (Fig. 1)."),
  figure("fig1_feed_vs_timetable.png", 2034, 1179, "Fig. 1. Mean absolute error of the real-time feed and the timetable, by prediction range (route 302, 13 days)."),
  P("**On weekdays, long-range predictions are consistently too early.** Predictions of 20–30 minutes were on average one minute early on weekdays, but showed no consistent bias on Saturdays, Sundays and holidays. The weekday bias appears both in the 32% of predictions that simply repeat the timetable and in those the feed has adjusted, which is consistent with the feed not fully allowing for delay that builds up along the route. A bus predicted too early can make riders wait longer, while a rider who arrives after an unexpectedly early departure may experience it much like a cancellation [3]."),
  figure("fig4_lateness_by_hour.png", 2040, 1179, "Fig. 2. Median minutes behind the timetable, by hour of arrival and day type."),
  P("**Problem statement:** On route 302, arrival predictions of 20–30 minutes are off by 135 seconds on average and 44% miss by more than two minutes; on weekdays they are consistently about one minute too early, consistent with delay building up faster than the feed predicts."));

add(H1("3. Method"),
  H2("3.1 Data and Pipeline"),
  P("Between September 30 and November 8, 2026, I logged DRT’s GTFS Realtime trip updates and vehicle positions for route 302 every 30 seconds on 13 days: eight weekdays and five days on the Saturday, Sunday or holiday schedule (652 trips and 27,047 stop visits between 08:00 and 23:00). Each actual arrival was estimated from vehicle positions (mean uncertainty 19 seconds) and compared with every prediction for that stop and with the archived timetable [1] (Fig. 3)."),
  figure("fig0_pipeline.png", 1641, 729, "Fig. 3. Data pipeline and the two options tested.", 6.3),
  H2("3.2 Measures"),
  P("Error is predicted minus actual arrival, so a negative error means too early. I report MAE and the share of predictions off by more than two minutes, in four prediction ranges: 0–5, 5–10, 10–20 and 20–30 minutes. Prediction range is the time ahead that the app displays, because riders see it and a correction can use it. Grouping instead by true time to arrival, known only afterwards, selects predictions by their outcome; it made Option B appear to worsen 5–10 minute predictions by 9%."),
  H2("3.3 Option A Model"),
  P("Each scheduled time is moved later by the 25th percentile of observed lateness for that stop, direction, day type and time of day, falling back to coarser groups when fewer than 20 visits exist. Only predictions that repeat the timetable change. The results are estimates, because they apply a new schedule to past running times."),
  H2("3.4 Option B Model"),
  P("Option B is a lookup table: for each day type and prediction range, it stores the median error on the training days and subtracts it from each new prediction. I compared it with a single offset per range and with a version adding five time-of-day bands. The day-type split mattered mainly on weekends, where a single offset made 20–30 minute predictions 3.6 seconds worse; adding time of day changed error by only 0.5 seconds (95% confidence interval −0.5 to 1.5). Because extra features added almost nothing, I did not test a more complex machine-learning model, consistent with TriMet’s experience [5]."),
  P("Both options were tested out of sample: fitted on 12 days and tested on the remaining day, for every day, with confidence intervals from 2,000 bootstrap resamples of trips. This is stricter than my proposal’s preliminary analysis, which keyed the correction on a value known only after the bus arrives, so the gains are smaller but realistic."));

add(H1("4. Evaluation Criteria"),
  P("Table 1 lists the criteria used to compare all three options. Accuracy carries the highest weight because it is the problem being solved. Rider coverage is weighted next because transit-dependent riders, who have the fewest alternatives, are already the most exposed to poor service [7]."),
  table("Table 1. Evaluation criteria and weights", [2600, 900, 5860], [
    ["Criterion", "Weight", "What is measured"],
    ["Accuracy", "30%", "Change in feed and timetable error, by prediction range and day type"],
    ["Rider coverage and equity", "20%", "Which riders benefit or are harmed: app users, timetable users, weekday and weekend riders"],
    ["Cost", "20%", "New spending and staff time"],
    ["Implementation effort and risk", "15%", "Integration work, time to deliver, ongoing operation, and how easily it can be reversed"],
    ["Privacy and data governance", "15%", "Data shared outside DRT and dependence on a supplier"],
  ]));

add(H1("5. Analysis of Solutions"),
  P("For the coming planning cycle the options compete for the same analyst and scheduling time, so the decision is which to pursue first. They are not permanent alternatives: A changes the schedule, while B and C change the predictions, so A could later be combined with B or C. Section 7 therefore presents the recommendation as a staged decision."),
  H2("5.1 Option A: Retime the Schedule from Observed Running Times"),
  P("Scheduling staff would reset route 302’s stop times to observed running times (Section 3.3). Cats [9] used vehicle location data from four Stockholm bus lines and found that drivers adjust their speed according to schedule-adherence information, so the timetable shapes how buses run as well as what riders are told. A median-based schedule was rejected because it would cut on-time performance from 56% to 45%."),
  P("Retiming cut timetable error by 22% on weekdays (311 to 244 seconds) and 12% on weekends, and lowered median weekday lateness from 3.6 to 2.1 minutes. Because it changes only the predictions that repeat the schedule, it reduced feed error across all predictions up to 30 minutes by 3.9% on weekdays and 2.6% on weekends, and improved 20–30 minute predictions on 12 of 13 test days, all except Thanksgiving (Figs. 4 and 5). The cost is mainly staff time in the regular service-change cycle."),
  P("The main risk is early running. Measured against the new times, buses more than one minute early would rise from 5.8% to 15.4% on weekdays and from 8.7% to 16.2% on weekends. Option A therefore works only if operators hold at timepoints rather than leave early. A cautious 10th-percentile retiming avoids extra early buses but removes almost all of the gain."),
  H2("5.2 Option B: In-House Correction Model"),
  P("A small DRT service would apply the Section 3.4 correction to each prediction before it reaches apps. Learned models can improve bus delay prediction [4], but results depend on local data: TriMet’s machine-learning models “did not produce significantly improved vehicle predictions over non-predicted systems” [5], and inconsistent evaluation standards make published gains hard to compare [6]."),
  P("On route 302, the correction reduced weekday error at 20–30 minutes by 8% (131 to 121 seconds), lowered the share of predictions off by more than two minutes from 43% to 38%, and improved every weekday test day. Across all predictions up to 30 minutes, it cut weekday error by 6.3% but left weekend error unchanged, because weekend predictions show little consistent bias. DRT would have to run a corrected real-time feed around the clock and retrain it after every schedule change, but it could be switched off immediately."),
  figure("fig2_option_A_vs_B.png", 3007, 1298, "Fig. 4. Change in feed error under Options A and B, by prediction range and day type (each day tested with corrections fitted on the other days; Option A is an estimate).", 6.5),
  figure("fig3_per_day.png", 2474, 1690, "Fig. 5. Change in 20–30 minute feed error on each test day under Options A and B (Option A is an estimate).", 5.6),
  H2("5.3 Option C: Commercial Prediction Service"),
  P("A vendor would replace DRT’s prediction engine. Swiftly reports that Pierce Transit’s predictions became 30–50% more accurate than its legacy system [10], but the figure is self-reported, accuracy is not defined, and the baseline is the agency’s previous system, so it cannot be transferred to route 302. Pricing is not public, procurement would take longer than either other option, and a third party would process DRT’s vehicle data, raising data-governance and lock-in questions. Option C could not be tested with the available data."));

add(H1("6. Comparison of Options"),
  P("Table 2 scores each option from 1 (poor) to 5 (strong). B scores higher on accuracy because it gives the larger weekday gain and improved every weekday test day; A gives smaller gains on both day types plus a large cut in timetable error, and C’s gains are unverified. A scores only 3 on coverage because its benefit to timetable users depends on preventing early running."),
  table("Table 2. Weighted comparison of options (scores 1–5)", [2600, 900, 1950, 1950, 1960], [
    ["Criterion", "Weight", "A: Retime", "B: Correction", "C: Vendor"],
    ["Accuracy", "30%", "3", "4", "3"],
    ["Rider coverage and equity", "20%", "3", "2", "3"],
    ["Cost", "20%", "5", "4", "1"],
    ["Implementation effort and risk", "15%", "3", "2", "2"],
    ["Privacy and data governance", "15%", "5", "4", "2"],
    ["**Weighted total**", "100%", "**3.70**", "**3.30**", "**2.30**"],
  ], { centerCols: true }),
  P("Option A leads on cost, privacy and effort. The ranking is sensitive to accuracy: if B’s weekday advantage were judged decisive (B 5, A 2), B would lead 3.60 to 3.40."));

add(H1("7. Recommendation"),
  P("I recommend a staged approach. **Stage 1: retime route 302 to the 25th percentile of observed running times at the next service change, with a rule that buses do not leave timepoints early.** Option B would give the larger weekday gain, carries no early-running risk and could be reversed immediately, but Option A goes first because it costs less, is the only option that also helps weekend riders and timetable users, and fits DRT’s existing service-change process with no new software, supplier or data sharing; it does, however, depend on operators holding at timepoints."),
  P("**Stage 2:** retrain Option B on the new schedule and pilot it for weekday predictions if the evaluation shows a remaining bias. If operations cannot enforce the no-early rule, Option B should go first instead, because it changes only the information riders see and can be reversed immediately."));

add(H1("8. Implementation Plan"),
  P("Table 3 sets out the plan. Each phase ends with a deliverable for your review before the next begins."),
  table("Table 3. Implementation plan for Option A", [1900, 1500, 4060, 1900], [
    ["Phase", "Timing", "Tasks", "Deliverable"],
    ["1. Extend data", "Weeks 1–4", "Log all service hours, including the 06:00–09:00 peak, and at least four more weekends; compute running-time percentiles by segment", "Running-time tables"],
    ["2. Draft schedule", "Weeks 5–8", "Draft the retimed schedule with the scheduling team; check layovers, vehicle blocks and operator shifts; agree the no-early-running rule with operations", "Approved schedule"],
    ["3. Publish", "Next service change", "Publish the updated GTFS; tell riders about changed times on the website and at stops", "Updated GTFS feed"],
    ["4. Evaluate", "8 weeks after launch", "Rerun the same tests: early departures, on-time rate, timetable and feed error by range and day type; decide whether to keep, adjust, or pilot Option B", "Evaluation memo"],
  ]));

add(H1("9. Ethical Considerations"),
  P("**Fairness.** Transit-dependent riders, particularly low-income riders and people with disabilities, have fewer alternatives and can already be poorly served by transit systems [7]. Option A is the only option that can also help riders without smartphones or data plans."),
  P("**Rider safety and harm.** Early departures strand riders, sometimes at night or in bad weather [3]. Because retiming could roughly double early running, the no-early rule is a condition of the recommendation, not an option, and early departures are the first check in the evaluation."),
  P("**Honesty.** My proposal’s estimate of a one-fifth gain used information not available at prediction time; this report replaces it with the stricter result, labels Option A’s figures as estimates, and reports its early-running risk."),
  P("**Privacy.** The analysis uses only vehicle and schedule data, with no information about individual riders. Options A and B keep it that way; Option C would send operational data to a third party under a contract DRT would need to review."));

add(H1("10. Limitations"),
  BUL("The analysis covers one route and 13 days, with little data before 09:00 and none in winter conditions."),
  BUL("Arrival times are estimated from vehicle positions, with about 19 seconds of uncertainty."),
  BUL("Option A’s estimates assume buses run as they did before; holding at timepoints would change running times."),
  BUL("Option C could not be tested, and its evidence comes from the vendor."),
  BUL("The criteria weights and scores are judgements, and the ranking of A and B is sensitive to them."));

add(H1("11. Conclusion"),
  P("Route 302’s real-time predictions are much better than its timetable, but they lose accuracy when riders need them most, and on weekdays they are consistently too early. Retiming the schedule, with early running prevented, is the lowest-cost way to improve information for weekday and weekend riders alike, and a correction model can then target any weekday bias that remains. With your approval, I can begin Phase 1 immediately."));

counting = false;

// --- references ---
const refs = [
  "MobilityData, “Durham Region Transit (mdb-726),” Mobility Database. [Online]. Available: https://mobilitydatabase.org/feeds/gtfs/mdb-726 (accessed Dec. 9, 2026).",
  "GTFS.org, “GTFS: Making public transit data universally accessible.” [Online]. Available: https://gtfs.org/static (accessed Dec. 9, 2026).",
  "S. Deblieck, P. Heineccius, L. Michael, and B. Thompson, “Transit manages reliability well, but could further improve customer experience,” King County Auditor’s Office, King County, WA, USA, Feb. 12, 2019. [Online]. Available: https://kingcounty.gov/en/independents/governance-and-leadership/government-oversight/auditors-office/reports-papers/reports/2019/transit-reliability (accessed Dec. 10, 2026).",
  "R. Barnes, S. Buthpitiya, J. Cook, A. Fabrikant, A. Tomkins, and F. Xu, “BusTr: Predicting bus travel times from real-time traffic,” in Proc. 26th ACM SIGKDD Int. Conf. Knowl. Discovery Data Mining (KDD), 2020, pp. 3243–3251, doi: 10.1145/3394486.3403376.",
  "TriMet, “Improve arrival predictions with machine learning model,” TriMet IMI Project, Portland, OR, USA, n.d. [Online]. Available: https://vi.trimet.org/imi/pdf/Improve%20Arrival%20Predictions%20with%20Machine%20Learning.pdf (accessed Dec. 10, 2026).",
  "T. Reich, M. Budka, D. Robbins, and D. Hulbert, “Survey of ETA prediction methods in public transport networks,” arXiv:1904.05037, Apr. 2019. [Online]. Available: https://arxiv.org/abs/1904.05037",
  "A. Lubitow, J. Rainer, and S. Bassett, “Exclusion and vulnerability on public transit: Experiences of transit dependent riders in Portland, Oregon,” Mobilities, vol. 12, no. 6, pp. 924–937, 2017, doi: 10.1080/17450101.2016.1253816.",
  "L. Liu and H. J. Miller, “Does real-time transit information reduce waiting time? An empirical analysis,” Transp. Res. Part A: Policy Pract., vol. 141, pp. 167–179, Nov. 2020, doi: 10.1016/j.tra.2020.09.014.",
  "O. Cats, “Determinants of bus riding time deviations: Relationship between driving patterns and transit performance,” J. Transp. Eng., Part A: Syst., vol. 145, no. 1, Art. no. 04018078, Jan. 2019, doi: 10.1061/JTEPBS.0000201.",
  "S. Lewis, “How Pierce Transit used Swiftly to improve prediction accuracy by up to 50%,” Swiftly, Apr. 1, 2024. [Online]. Available: https://www.goswift.ly/blog/how-pierce-transit-used-swiftly-to-improve-prediction-accuracy-by-up-to-50 (accessed Dec. 10, 2026).",
];
add(new Paragraph({ children: [new PageBreak()] }), new Paragraph({ text: "References", heading: HeadingLevel.HEADING_1 }));
refs.forEach((r, i) => add(new Paragraph({ spacing: { after: 120 }, indent: { left: 540, hanging: 540 },
  children: [new TextRun({ text: `[${i + 1}]\t`, size: 22 }), new TextRun({ text: r, size: 22 })],
  tabStops: [{ type: "left", position: 540 }] })));

if (process.env.AI_APPENDIX !== "0") add(new Paragraph({ text: "Appendix A: Statement on the Use of AI", heading: HeadingLevel.HEADING_1, spacing: { before: 480, after: 120 } }),
  new Paragraph({ alignment: AlignmentType.JUSTIFIED, spacing: { after: 160, line: 276 }, children: runs(
  "I used Claude (Anthropic), a generative AI assistant, as permitted for this assignment. It helped me write and debug the Python scripts used to log and analyse the route 302 data, check the analysis for errors (including the method flaw described in Section 3.4), produce the figures, and draft and edit this report. I chose the topic and organization, collected the data, reviewed every result, and opened and checked each source listed in the References. I am responsible for the content of this report.") }));

// ================================================================ DOCUMENT ===
const doc = new Document({
  creator: "Noshin Faria",
  title: "Improving Real-Time Arrival Predictions on Durham Region Transit Route 302",
  styles: {
    default: { document: { run: { font: FONT, size: 24 } } },
    paragraphStyles: [
      { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { font: FONT, size: 30, bold: true, color: "1F3864" },
        paragraph: { spacing: { before: 320, after: 140 }, keepNext: true, outlineLevel: 0 } },
      { id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { font: FONT, size: 26, bold: true, color: "2F5496" },
        paragraph: { spacing: { before: 220, after: 100 }, keepNext: true, outlineLevel: 1 } },
    ],
  },
  numbering: { config: [
    { reference: "bul", levels: [{ level: 0, format: LevelFormat.BULLET, text: "•", alignment: AlignmentType.LEFT,
      style: { paragraph: { indent: { left: 540, hanging: 270 } } } }] },
    { reference: "num", levels: [{ level: 0, format: LevelFormat.DECIMAL, text: "%1.", alignment: AlignmentType.LEFT,
      style: { paragraph: { indent: { left: 540, hanging: 270 } } } }] },
  ] },
  sections: [
    { properties: { page: { size: { width: 12240, height: 15840 }, margin: { top: 1440, bottom: 1440, left: 1440, right: 1440 } } },
      children: title },
    { properties: { page: { size: { width: 12240, height: 15840 }, margin: { top: 1440, bottom: 1440, left: 1440, right: 1440 },
        pageNumbers: { start: 1 } } },
      footers: { default: new Footer({ children: [new Paragraph({ alignment: AlignmentType.CENTER,
        children: [new TextRun({ children: [PageNumber.CURRENT], size: 20 })] })] }) },
      children: body },
  ],
});

const out = process.env.OUT || path.join(PROJ, "analytical_report", "Analytical_Report_Route302.docx");
Packer.toBuffer(doc).then((buf) => { fs.writeFileSync(out, buf); console.log(out); console.log("body words:", words); });
