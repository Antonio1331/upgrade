(async () => {
  const root = document.getElementById("erp");
  if (!root || root.dataset.started) return;
  root.dataset.started = "1";
  const $ = (s) => document.querySelector(s),
    $$ = (s) => [...document.querySelectorAll(s)];
  let lang = localStorage.lang || "ru",
    dark = localStorage.dark === "true",
    page = "home",
    period = 30,
    interval = "daily",
    charts = [],
    db,
    admin,
    teacher,
    student,
    me,
    day,
    debts,
    nav,
    limit = 60,
    filter = "",
    query = "",
    busy = false;
  function theme() {
    document.documentElement.classList.toggle("dark", dark);
    document.documentElement.lang = lang;
    document.cookie =
      "django_language=" +
      encodeURIComponent(lang) +
      "; path=/; max-age=31536000; SameSite=Lax";
  }
  theme();
  const url = () => "/api/erp";
  const scripts = ["lang", "icons", "chart", "htmx"].map(
    (n) =>
      new Promise((resolve, reject) => {
        let s = document.createElement("script");
        s.src = "/ui/" + n + ".js";
        s.onload = resolve;
        s.onerror = reject;
        document.head.append(s);
      }),
  );
  const initial = JSON.parse($("#initial-state").textContent);
  const t = (k) => window.words?.[k]?.[["uz", "ru", "en"].indexOf(lang)] ?? k,
    E = (v) =>
      String(v ?? "").replace(
        /[&<>"']/g,
        (c) =>
          ({
            "&": "&amp;",
            "<": "&lt;",
            ">": "&gt;",
            '"': "&quot;",
            "'": "&#39;",
          })[c],
      ),
    icon = (k) => `<i data-lucide="${k}"></i>`,
    icons = () => lucide.createIcons(),
    btn = (a, text, cls = "", label = "") =>
      `<button type="button" class="${cls}" data-a="${E(a)}" ${label ? `aria-label="${E(t(label))}" title="${E(t(label))}"` : ""}>${text}</button>`,
    ib = (a, i, l = a) => btn(a, icon(i), "icon", l),
    add = (a) => btn("form:" + a, icon("plus") + t(a), "primary"),
    opt = (a, label, i = "chevron-down") => btn(a, label + icon(i), "plain"),
    money = (x) => Number(x).toLocaleString("fr-FR").replaceAll("\u202f", " "),
    sum = (x) => `<span class="money">${money(x)}</span>`,
    badge = (text, c = "positive") => `<span class="badge ${c}">${text}</span>`,
    avatar = (s) =>
      `<span class="avatar">${E(
            s?.name
              ?.split(" ")
              .map((n) => n[0])
              .join("")
              .slice(0, 2),
          )}</span>`,
    person = (s, action) =>
      s
        ? btn(action || "person:" + s.id, avatar(s) + E(s.name), "person")
        : "—",
    by = (key, id) => db[key]?.find((s) => s.id == id),
    name = (k, id) => E(by(k, id)?.name || "—"),
    ds = (d) => new Date(d).toISOString().slice(0, 10),
    shift = (d, n) => ds(+new Date(d) + 86400000 * n),
    diff = (a, b) => Math.round((new Date(a) - new Date(b)) / 86400000),
    date = (d) => (d ? d.slice(0, 10).split("-").reverse().join(".") : "—"),
    local = (d) => new Date(+new Date(d) + 18000000).toISOString(),
    dt = (d) => date(local(d)) + " " + local(d).slice(11, 16),
    more = (k) => btn("go:" + k, t("see") + icon("arrow-right"), "more"),
    panel = (title, body, right = "") =>
      `<section class="box"><div class="panelTitle"><h2>${t(title)}</h2>${right}</div>${body}</section>`,
    empty = () => `<div class="empty">${t("empty")}</div>`;
  const accents = ["#275de8", "#139e76", "#8954e9", "#ed922e"],
    colors = ["#285ce6", "#845ce6", "#20b89a", "#f7b64a", "#55bbf3"],
    methods = ["cash", "Uzcard/Humo", "Payme", "Click", "transfer"];
  function set(data) {
    db = data;
    me = data.me;
    admin = ["superadmin", "admin"].includes(me.role);
    teacher = me.role === "teacher";
    student = me.role === "student";
    day = day || db.today;
    db.leads?.sort(
      (a, b) =>
        Number(["paid", "lost"].includes(a.status)) -
        Number(["paid", "lost"].includes(b.status)),
    );
    debts = db.students
      .filter((s) => s.balance < 0 || (s.due && diff(s.due, db.today) <= 3))
      .sort(
        (a, b) =>
          (a.due || db.today).localeCompare(b.due || db.today) || a.id - b.id,
      );
    let pending = db.tasks?.filter((t) => !t.done).length;
    nav = [
      [
        "main",
        ["home", "layout-dashboard"],
        ...(admin
          ? [
              [
                "leads",
                "contact-round",
                db.leads.filter(
                  (s) => s.status === "new" || s.status === "booked",
                ).length,
              ],
              ["tasks", "list-checks", pending],
            ]
          : []),
      ],
      [
        "study",
        ...(!student ? [["students", "graduation-cap"]] : []),
        ...(admin ? [["teachers", "users-round"]] : []),
        ["groups", "layers-3"],
        ["schedule", "calendar-days"],
        ...(admin
          ? [["trials", "book-open"]]
          : [
              ...(teacher ? [["attendance", "clipboard-check"]] : []),
              ["homework", "book-open"],
              ["tests", "chart-no-axes-combined"],
            ]),
        ...(!teacher ? [["certs", "award"]] : []),
      ],
      ...(me.role === "superadmin"
        ? [
            [
              "finance",
              ["payments", "wallet"],
              ...(admin ? [["debtors", "circle-alert", debts.length]] : []),
            ],
          ]
        : []),
      ...(me.role === "superadmin" ? [["system", ["audit", "history"]]] : []),
    ];
    syncNotificationBell();
  }
  function syncNotificationBell() {
    const bell = document.querySelector('[data-a="notifications"]');
    if (!bell) return;
    let dot = bell.querySelector("i");
    const hasUnread = (db?.unread_notifications || 0) > 0 ||
      (admin && db?.tasks?.some((task) => !task.done));
    if (hasUnread && !dot) {
      dot = document.createElement("i");
      bell.append(dot);
    } else if (!hasUnread && dot) {
      dot.remove();
    }
    dot?.classList.toggle("hasUnread", hasUnread);
  }
  function render() {
    theme();
    charts.forEach((c) => c.destroy());
    charts = [];
    close();
    let home = page === "home";
    let title = home ? "home" : page;
    root.innerHTML = `<div class="shade" data-a="menu"></div><aside><div class="brand"><img src="/ui/upgrade.svg" alt=""><b>UPGRADE<em>LANGUAGES ACADEMY</em></b></div><nav>${nav.map(([k, ...items]) => `<h4>${t(k)}</h4>` + items.map(([p, i, n]) => btn("go:" + p, icon(i) + (p === "home" ? t("dashboard") : p === "leads" ? "CRM · " + t(p) : t(p)) + (n ? `<span class="count ${p === "debtors" ? "negative" : ""}">${n}</span>` : ""), p === page ? "active" : "")).join("")).join("")}</nav><footer>${admin ? btn("manage", icon("sliders-horizontal") + t("manage")) : ""}${btn("settings", icon("settings") + t("settings"))}</footer></aside>
<div class="workspace"><header>${ib("menu", "panel-left")}<div class="divider"></div>${btn("search", icon("search") + t("search") + "<kbd>Ctrl K</kbd>", "search", "search")}<div class="options">${btn("lang", `<img alt="" class="flag" src="/ui/${lang === "en" ? "gb" : lang}.svg">` + lang.toUpperCase() + icon("chevron-down"), "lang", "language")}${ib("theme", dark ? "sun" : "moon")}${btn("notifications", icon("bell") + ((db.unread_notifications || 0) > 0 || (admin && db.tasks?.some((a) => !a.done)) ? "<i></i>" : ""), "icon", "notifications")}</div><div class="divider"></div>${btn("profile", avatar(me) + `<span><strong>${E(me.name)}</strong><small>${t(me.role)}</small></span>` + icon("chevron-down"), "profile", "profile")}</header>
<main><div class="titlebar"><h1>${t(title)}${home ? `<span class="live">${t("live")}</span>` : ""}</h1><div class="options">${actions()}</div></div><div id="body">${home ? dashboard() : listPage()}</div></main></div>`;
    icons();
    if (home && me.role === "superadmin") graph();
    if (student && (home || page === "tests")) progress();
    if (!home) fill();
    htmx.process(root);
  }
  function actions() {
    if (admin) {
      if (page === "home")
        return (
          opt("period", icon("calendar-days") + t("period" + period)) +
          btn("quick", icon("plus") + t("add"), "primary")
        );
      return (
        {
          schedule: add("room") + add("lesson"),
          students: add("student"),
          teachers: add("teacher"),
          groups: add("group"),
          leads: add("lead"),
          trials: add("lead"),
          payments: add("payment"),
          debtors: add("payment"),
          certs: add("issue"),
        }[page] || ""
      );
    }
    if (teacher)
      return page === "home"
        ? add("test") + add("homework")
        : page === "tests"
          ? add("test")
          : page === "homework"
            ? add("homework")
            : "";
    return db.voted ? badge(t("voted")) : add("vote");
  }
  function bounds() {
    const now = new Date(db.today),
      ym = now.getUTCMonth(),
      y = now.getUTCFullYear();
    if (period === 365)
      return [ds(Date.UTC(y, ym - 11, 1)), ds(Date.UTC(y, ym - 23, 1))];
    return [shift(db.today, 1 - period), shift(db.today, 1 - 2 * period)];
  }
  function spark(
    i,
    src = [db.payments, db.students, db.groups, db.leads][i],
    key = ["date", "start", "created", "created"][i],
    isAmount = i === 0,
  ) {
    if (!Array.isArray(src) || (src.length && !src.some((row) => row[key] != null)))
      return "";
    const start = bounds()[0],
      span = diff(db.today, start);
    const step = Math.max(1, Math.round(span / 13)),
      series = Array.from({ length: 14 }, (_, index) => {
        let until = shift(start, Math.floor((index * span) / 13)),
          from = shift(until, -step * 2);
        return src.reduce((value, row) => {
          let raw = row[key];
          if (raw == null) return value;
          let d = String(raw).slice(0, 10);
          return (
            value +
            (d <= until && (i === 1 || i === 2 || d > from)
              ? isAmount
                ? row.amount
                : 1
              : 0)
          );
        }, 0);
      }),
      min = Math.min(...series),
      range = Math.max(...series) - min;
    let a = series.map((x) => (range ? 5 + (29 * (x - min)) / range : 15)),
      path = "M0 " + (39 - a[0]);
    for (let j = 1; j < a.length; j++)
      path += ` C${j * 8 - 4} ${39 - a[j - 1]},${j * 8 - 4} ${39 - a[j]},${j * 8} ${39 - a[j]}`;
    return `<svg class="spark" viewBox="0 0 104 40" preserveAspectRatio="none"><path d="${path}V40H0Z" fill="${accents[i]}" opacity=".075"/><path d="${path}" stroke="${accents[i]}" stroke-width="2" fill="none" stroke-linecap="round"/></svg>`;
  }
  function metric(i, k, ic, val, old, currency = false, trend) {
    let delta = "";
    if (old !== undefined) {
      let d = old ? Math.round((val / old - 1) * 1000) / 10 : val ? 100 : 0;
      delta = `<div title="${t("previous")}: ${money(old)}">${badge(icon(d < 0 ? "trending-down" : "trending-up") + (d > 0 ? "+" : "") + d + "%", d < 0 ? "negative" : "positive")}</div>`;
    }
    return `<section class="box metric"><div class="metricTitle"><span class="tile" style="color:${accents[i]}">${icon(ic)}</span>${t(k)}</div><div class="value ${currency ? "mono" : ""}">${money(val)}${currency ? ` <small>${t("money")}</small>` : ""}</div>${delta}${trend ? spark(i, ...trend) : spark(i)}</section>`;
  }
  function table(head, rows) {
    return !rows.length
      ? empty()
      : `<div class="tableWrap"><table><thead><tr>${head
          .split(" ")
          .map((k) => `<th>${t(k)}</th>`)
          .join(
            "",
          )}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((c) => `<td>${c ?? "—"}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
  }
  function debtTable(arr, short = false) {
    return table(
      "student group debt status" + (short ? "" : " phone "),
      arr.map((s) => {
        let n = diff(s.due || db.today, db.today);
        if (s.balance < 0) n = Math.min(n, -1);
        return [
          person(s),
          name("groups", s.group),
          sum(Math.max(0, -s.balance)) + " " + t("money"),
          badge(
            n === 0
              ? t("today")
              : Math.abs(n) + " " + t(n < 0 ? "late" : "left"),
            n <= 0 ? "negative" : "warning",
          ),
          ...(!short
            ? [E(s.phone), btn("form:payment::" + s.id, t("payment"), "tab")]
            : []),
        ];
      }),
    );
    $$(".chartSkeleton").forEach((el) => el.remove());
  }
  function rankings(people, isT = false) {
    return `<div class="rank">${people.map((s, i) => `<div class="row"><span>${i + 1}</span>${person(s)}<span class="star mono">${isT ? icon("star") + Number(s.rating || 0).toFixed(2) + (s.reviews ? `<small class="muted"> (${s.reviews})</small>` : "") : s.score}</span></div>`).join("") || empty()}</div>`;
  }
  function reviewsList(items) {
    if (!items?.length) return empty();
    return `<div class="reviewList">${items
      .slice(0, 8)
      .map(
        (r) =>
          `<div class="reviewItem"><div class="row"><strong>${"★".repeat(r.stars)}</strong><span class="muted">${E(r.group)}</span><time class="muted flexend">${date(r.created_at)}</time></div>${r.comment ? `<p>${E(r.comment)}</p>` : ""}</div>`,
      )
      .join("")}</div>`;
  }
  function dashboard() {
    if (!admin) {
      let s = by("students", me.id),
        teacherInfo = by("teachers", me.id);
      let info = student
        ? {
            balance: money(s?.balance ?? 0) + " " + t("money"),
            score: s?.score ?? 0,
            rank: db.rank ?? "—",
          }
        : {
            weightedRating: Number(teacherInfo?.rating ?? 0).toFixed(2),
            rawRating: Number(teacherInfo?.raw_rating ?? 0).toFixed(2),
            earned: money(db.earned),
            students: db.students.length,
          };
      return `<div class="metrics">${Object.entries(info)
        .map(
          ([k, v]) =>
            `<div class="box tileCard"><span class="muted">${t(k)}</span><strong class="score">${v}</strong></div>`,
        )
        .join(
          "",
        )}</div><div class="split">${student ? progressPanel() : panel("schedule", schedule(db.lessons.filter((l) => !l.done).slice(0, 8)), more("schedule"))}${student ? panel("schedule", schedule(db.lessons.filter((l) => !l.done || db.rateable_lessons?.includes(l.id)).slice(0, 8)), more("schedule")) : panel("rankings", rankings(db.students.slice(0, 10)))}</div>${teacher && db.teacher_reviews?.length ? `<div class="split">${panel("recentReviews", reviewsList(db.teacher_reviews))}<div></div></div>` : ""}`;
    }
    let [start, prior] = bounds(),
      pays = (db.payments || []).filter((p) => p.date >= start && p.date <= db.today),
      old = (db.payments || []).filter((p) => p.date >= prior && p.date < start),
      total = (a) => a.reduce((x, p) => x + p.amount, 0),
      leads = db.leads.filter((l) => l.created >= start),
      value = total(pays);
    if (me.role === "admin") return `<div class="metrics">${metric(0, "active", "graduation-cap", db.students.length, undefined, false, [db.students, "start", false])}${metric(1, "totalGroups", "layers-3", db.groups.length, undefined, false, [db.groups, "created", false])}${metric(2, "newLeads", "contact-round", leads.length, db.leads.filter((l) => l.created < start && l.created >= prior).length, false, [db.leads, "created", false])}${metric(3, "trials", "book-open", db.trials.length, undefined, false, [db.trials, "start", false])}</div><div class="split">${panel("schedule", schedule(db.lessons.filter((l) => !l.done).slice(0, 8)), more("schedule"))}${panel("rating", rankings(db.teachers.slice(0, 5), true), more("teachers"))}</div>`;
    return `<div class="metrics">${metric(0, "revenue", "wallet", value, total(old), true)}${metric(1, "active", "graduation-cap", db.students.length, db.students.filter((s) => s.start < start).length)}${metric(2, "totalGroups", "layers-3", db.groups.length, db.groups.filter((g) => g.created < start).length)}${metric(3, "newLeads", "contact-round", leads.length, db.leads.filter((l) => l.created < start && l.created >= prior).length)}</div>
<div class="split">${panel("trend", `<div class="legend"><span><i></i>${t("current")}</span><span><i></i>${t("previous")}</span></div><div class="chart"><div class="chartSkeleton bg-slate-200 dark:bg-zinc-800 animate-pulse"></div><canvas id="line"></canvas></div>`, btn("interval", t(interval) + icon("chevron-down"), "tab"))}
${panel(
  "methods",
  `<div class="donut"><div class="chartSkeleton bg-slate-200 dark:bg-zinc-800 animate-pulse"></div><canvas id="ring"></canvas><div><b class="mono">${pays.length}</b><small>${t("payments")}</small></div></div><div class="methods">${methods
    .map((m, i) => {
      let a = total(pays.filter((p) => p.method === m));
      return `<div class="row"><i class="dot" style="background:${colors[i]}"></i>${t(m)}<b>${value ? ((100 * a) / value).toFixed(1) : 0}%</b><span class="sum mono">${money(a)}</span></div>`;
    })
    .join("")}</div>`,
  ib("options", "ellipsis", "methods"),
)}</div>
<div class="split">${panel("debtors", debtTable(debts.slice(0, 5), true), more("debtors"))}${panel("rating", rankings(db.teachers.slice(0, 5), true), more("teachers"))}</div>`;
  }
  function line(labels, values, prev) {
    let style = getComputedStyle(document.documentElement),
      c = (k) => style.getPropertyValue("--" + k),
      col = c("accent"),
      ds = [
        {
          label: t("current"),
          data: values,
          borderColor: col,
          backgroundColor: ({chart}) => {
            const g=chart.ctx.createLinearGradient(0,0,0,chart.height);
            g.addColorStop(0,"rgba(48,112,255,.24)"); g.addColorStop(1,"rgba(48,112,255,0)"); return g;
          },
          fill: true,
          borderWidth: 2.9,
          pointRadius: values.length > 14 ? 0 : 3,
          pointBackgroundColor: col,
          pointHoverBorderColor: c("card"),
          pointHoverBackgroundColor: col,
          pointHoverRadius: 5,
          tension: 0.39,
          cubicInterpolationMode: "monotone",
        },
      ];
    if (prev)
      ds.push({
        label: t("previous"),
        data: prev,
        borderColor: c("line"),
        borderWidth: 1.9,
        borderDash: [5, 5],
        pointRadius: 0,
        tension: 0.4,
      });
    charts.push(
      new Chart($("#line"), {
        type: "line",
        data: { labels, datasets: ds },
        options: {
          animation: false,
          maintainAspectRatio: false,
          interaction: { intersect: false, mode: "index" },
          plugins: {
            legend: { display: false },
            tooltip: {
              callbacks: {
                label: (v) => v.dataset.label + ": " + money(v.raw),
              },
            },
          },
          scales: {
            x: {
              ticks: {
                maxRotation: 0,
                autoSkip: true,
                maxTicksLimit: innerWidth < 600 ? 5 : 8,
                color: c("muted"),
                font: { family: "Inter", size: 11.5 },
                padding: 9,
              },
              grid: { display: false },
              border: { display: false },
            },
            y: {
              beginAtZero: true,
              suggestedMax: prev ? undefined : 100,
              ticks: {
                maxTicksLimit: 6,
                color: c("muted"),
                padding: 10,
                font: { family: "Inter", size: 11.5 },
                callback: (v) =>
                  v >= 1000000
                    ? +(v / 1e6).toFixed(1) + " " + t("million")
                    : money(v),
              },
              grid: { color: c("edge"), drawTicks: false },
              border: { display: false, dash: [4, 4] },
            },
          },
        },
      }),
    );
    $$(".chartSkeleton").forEach((el) => el.remove());
  }
  function graph() {
    let [start, prior] = bounds(),
      size = interval === "weekly" ? 7 : 1,
      monthly = interval === "monthly",
      n = monthly ? 12 : Math.ceil((diff(db.today, start) + 1) / size),
      arr = Array(n).fill(0),
      prev = arr.slice(),
      amount = methods.map(() => 0),
      first = new Date(start);
    let labels = arr.map((_, i) => {
      let d = monthly
        ? new Date(Date.UTC(first.getUTCFullYear(), first.getUTCMonth() + i, 1))
        : new Date(shift(start, i * size));
      return (
        (monthly ? "" : d.getUTCDate() + " ") +
        t("months").split(",")[d.getUTCMonth()]
      );
    });
    for (let p of db.payments) {
      if (p.date < prior || p.date > db.today) continue;
      let current = p.date >= start,
        base = current ? start : prior,
        idx = Math.floor(diff(p.date, base) / size);
      if (monthly) {
        let d = new Date(p.date),
          b = new Date(base);
        idx =
          (d.getUTCFullYear() - b.getUTCFullYear()) * 12 +
          d.getUTCMonth() -
          b.getUTCMonth();
      }
      if (current) {
        if (idx >= 0 && idx < arr.length) arr[idx] += p.amount;
        let mi = methods.indexOf(p.method);
        if (mi >= 0) amount[mi] += p.amount;
      } else if (idx >= 0 && idx < prev.length) prev[idx] += p.amount;
    }
    line(labels, arr, prev);
    charts.push(
      new Chart($("#ring"), {
        type: "doughnut",
        data: {
          labels: methods.map(t),
          datasets: [
            {
              data: amount,
              backgroundColor: colors,
              borderColor: dark ? "#18181b" : "#fff",
              borderWidth: 3,
              borderRadius: 4,
            },
          ],
        },
        options: {
          animation: false,
          cutout: "72%",
          plugins: { legend: { display: false } },
        },
      }),
    );
    $$(".chartSkeleton").forEach((el) => el.remove());
  }
  const progressPanel = () =>
    panel("progress", '<div class="chart"><canvas id="line"></canvas></div>');
  function progress() {
    line(
      db.tests.map((s) => date(s.date)),
      db.tests.map((s) => s.overall),
    );
  }
  const act = (k, id, text = k) => btn("form:" + k + ":" + id, t(text), "tab"),
    statuses = ["new", "booked", "attended", "paid", "lost"],
    statusLabel = (k) => t(k === "booked" ? "trial" : k === "attended" ? "confirmed" : k),
    status = (k) =>
      badge(
        statusLabel(k),
        k === "lost" ? "negative" : k === "new" ? "warning" : "positive",
      );
  function schedule(lessons) {
    let rows = [...new Set(lessons.map((l) => l.start))];
    return table(
      "start " +
        db.rooms.map((r) => E(r.name).replaceAll(" ", "&nbsp;")).join(" "),
      rows.map((time) => [
        dt(time),
        ...db.rooms.map((r) =>
          lessons
            .filter((l) => l.start === time && l.room_id === r.id)
            .map(
              (l) =>
                `<div class="slot">${name("groups", l.group_id)}<br>${name("teachers", l.actual_teacher_id)}<br>${local(l.start).slice(11, 16)} – ${local(l.end).slice(11, 16)}<br>${l.done ? badge(t("done")) + (student && db.rateable_lessons?.includes(l.id) ? " " + btn("rate-lesson:" + l.id, icon("star") + t("rateLesson"), "tab") : "") : admin ? act("substitute", l.id) : teacher && l.start <= new Date(db.now).toISOString() ? act("conduct", l.id) : ""}</div>`,
            )
            .join(""),
        ),
      ]),
    );
  }
  function listPage() {
    return (
      (student && page === "tests" ? progressPanel() : "") +
      `<section class="dataPanel"><div class="filters">${page === "schedule" ? ib("prev", "chevron-left", "date") + `<input id="day" type="date" value="${day}">` + ib("next", "chevron-right", "date") + btn("today", t("today"), "tab") : `<input type="search" id="filter" placeholder="${t("search")}" value="${E(query)}">`}${page === "leads" ? `<select id="status"><option value="">${t("all")}</option>${statuses.map((k) => `<option value="${k}" ${k === filter ? "selected" : ""}>${statusLabel(k)}</option>`).join("")}</select>` : ""}</div><div id="listing"></div></section>`
    );
  }
  function fill() {
    let data =
      page === "debtors"
        ? debts
        : page === "schedule"
          ? db.lessons.filter((l) => local(l.start).slice(0, 10) === day)
          : db[page] || [];
    if (page === "leads" && filter)
      data = data.filter((l) => l.status === filter);
    if (query)
      data = data.filter((r) =>
        [
          ...Object.values(r),
          name("students", r.student_id),
          name("leads", r.lead_id),
          name("groups", r.group || r.group_id),
          name("teachers", r.teacher_id),
          t(r.method),
        ]
          .join(" ")
          .toLowerCase()
          .includes(query.toLowerCase()),
      );
    let rows = data.slice(0, limit),
      html = "",
      tbl = (h, f) => (html = table(h, rows.map(f)));
    switch (page) {
      case "schedule":
        html = schedule(rows);
        break;
      case "debtors":
        html = debtTable(rows);
        break;
      case "students":
        tbl(
          "student group score" + (admin ? " phone " : " "),
          (s) => [
            person(s),
            name("groups", s.group),
            s.score,
            ...(admin
              ? [
                  E(s.phone),
                  btn("form:payment::" + s.id, t("payment"), "tab"),
                  btn("form:student:" + s.id, t("edit"), "tab"),
                  btn("delete_student:" + s.id, t("delete"), "tab"),
                ]
              : [act("test", s.id)]),
          ],
        );
        break;
      case "teachers":
        tbl("teacher groups score", (s) => [
          person(s),
          db.groups.filter((g) => g.teacher_id === s.id).length,
          `<span class="star">${icon("star")}${s.rating.toFixed(2)}</span>`,
          ...(admin ? [btn("form:teacher:" + s.id, t("edit"), "tab"), btn("delete_teacher:" + s.id, t("delete"), "tab")] : []),
        ]);
        break;
      case "groups":
        tbl("group teacher students" + (teacher || me.role === "admin" ? "" : " plan price"), (g) => [
          btn("group:" + g.id, E(g.name)),
          name("teachers", g.teacher_id),
          db.students.filter((s) => s.group === g.id).length,
          ...(teacher || me.role === "admin" ? [] : [t(g.plan), sum(g.price)]),
          ...(admin ? [btn("form:group:" + g.id, t("edit"), "tab"), btn("delete_group:" + g.id, t("delete"), "tab")] : []),
        ]);
        break;
      case "tasks":
        tbl("tasks lead phone date status", (r) => [
          t(r.kind),
          name("leads", r.lead_id),
          E(by("leads", r.lead_id)?.phone || ""),
          dt(r.due),
          r.done ? badge(t("done")) : act("task", r.id),
        ]);
        break;
      case "trials":
        tbl("lead phone date price status", (r) => {
          let l = by("leads", r.lead_id) || {};
          return [
            E(l.name),
            E(l.phone),
            dt(r.start),
            sum(r.price),
            l.status === "booked" ? act("attended", l.id) : status(l.status),
          ];
        });
        break;
      case "leads":
        tbl("lead phone source status action", (r) => [
          E(r.name),
          E(r.phone),
          t(r.source),
          status(r.status),
          r.status === "lost"
            ? E(r.reason)
            : r.status === "paid"
              ? name("students", r.student_id)
              : `<div class="row">${act(statuses[statuses.indexOf(r.status) + 1], r.id)}${act("lost", r.id)}</div>`,
        ]);
        break;
      case "payments":
        tbl("date student method amount ", (r) => [
          date(r.date),
          name("students", r.student_id),
          t(r.method),
          sum(r.amount),
          admin
            ? ib("form:payment:" + r.id, "pencil", "edit") +
              ib("form:remove:" + r.id, "trash-2", "remove")
            : "",
        ]);
        break;
      case "certs":
        tbl("student level date ", (r) => [
          name("students", r.student_id),
          E(r.level),
          date(r.issued),
          `<a target="_blank" class="tab" href="/verify/${r.code}?pdf=1">${icon("download")} PDF</a>`,
        ]);
        break;
      case "audit":
        tbl("date name action ID old next", (r) => [
          dt(r.created),
          E(r.actor__first_name),
          t(r.action),
          E(r.target),
          ...["old", "new"].map(
            (k) => `<div class="wrap mono">${E(JSON.stringify(r[k]))}</div>`,
          ),
        ]);
        break;
      case "attendance":
        tbl("date student present grade ", (r) => [
          dt(by("lessons", r.lesson_id)?.start),
          E(r.student__first_name),
          t(r.present ? "yes" : "no"),
          r.grade,
          act("grade", r.id, "edit"),
        ]);
        break;
      case "tests":
        tbl("date student Speaking Listening Reading Writing score", (r) => [
          date(r.date),
          name("students", r.student || r.student_id),
          r.speaking,
          r.listening,
          r.reading,
          r.writing,
          (r.speaking + r.listening + r.reading + r.writing) / 4,
        ]);
        break;
      case "homework":
        $("#listing").innerHTML =
          `<div id="hw-host" hx-get="/partials/homework" hx-trigger="load" hx-swap="innerHTML"><div class="hwGrid"><div class="skelBlock bg-slate-200 dark:bg-zinc-800 animate-pulse"></div><div class="skelBlock bg-slate-200 dark:bg-zinc-800 animate-pulse"></div></div></div>`;
        if (typeof htmx !== "undefined" && htmx.process) htmx.process($("#listing"));
        return;
    }
    $("#listing").innerHTML =
      html +
      (data.length > rows.length
        ? `<div class="filters">${btn("more", t("more") + " (" + (data.length - rows.length) + ")", "plain")}</div>`
        : "");
    icons();
  }
  function close() {
    $$(".backdrop,.menu").forEach((e) => e.remove());
  }
  function modal(title, body, form = false) {
    close();
    root.insertAdjacentHTML(
      "beforeend",
      `<div class="backdrop"><section class="box modal" role="dialog" aria-modal="true"><div class="panelTitle"><h2>${title}</h2>${ib("close", "x")}</div>${form ? body : `<div class="modalBody">${body}</div>`}</section></div>`,
    );
    icons();
    $(".modal input:not([type=hidden])")?.focus();
  }
  function menu(el, items) {
    let rect = el.getBoundingClientRect();
    close();
    root.insertAdjacentHTML(
      "beforeend",
      `<div class="menu box">${items.map(([a, title, i, selected]) => btn(a, (i ? icon(i) : "") + title, selected ? "selected" : "")).join("")}</div>`,
    );
    let m = $(".menu");
    m.style.right =
      Math.max(
        10,
        Math.min(innerWidth - m.offsetWidth - 10, innerWidth - rect.right),
      ) + "px";
    m.style.top =
      Math.max(
        10,
        Math.min(innerHeight - m.offsetHeight - 10, rect.bottom + 7),
      ) + "px";
    icons();
  }
  const fields = {
    student: "name phone username password group",
    admin: "name phone username password",
    teacher: "name phone username password",
    lead: "name phone source",
    booked: "start price",
    lost: "reason",
    paid: "username password group amount method",
    room: "name",
    group: "name language teacher plan price size wage",
    lesson: "group room start end repeat",
    substitute: "teacher",
    payment: "student amount method",
    move: "group",
    issue: "student level",
    discount: "discount",
    homework: "group title description deadline attachment",
    vote: "stars comment",
    grade: "present grade",
    test: "student speaking listening reading writing",
  };
  function form(a, id = "", sid = "") {
    let row =
        {
          payment: by("payments", id),
          grade: by("attendance", id),
          discount: by("students", id),
          student: by("students", id),
          teacher: by("teachers", id),
          group: by("groups", id),
        }[a] || {},
      data = {
        price: a === "booked" ? 0 : 600000,
        size: 12,
        wage: 100000,
        repeat: 1,
        deadline: shift(db.today, 1),
        student: sid || id || "",
        start: day + "T09:00",
        end: day + "T10:30",
        ...row,
        present: row.present === false ? "no" : "yes",
      };
    if (data.name === undefined && (a === "student" || a === "teacher")) data.name = data.first_name || "";
    let list = (fields[a] || "")
        .split(" ")
        .filter((k) => k && !(k === "student" && id && a !== "test")),
      choices = {
        student: db.students,
        group: db.groups,
        teacher: db.teachers,
        room: db.rooms,
        method: methods,
        language: ["English", "Русский"],
        plan: ["monthly", "package"],
        present: ["yes", "no"],
        source: ["Instagram", "Telegram", "call", "walk"],
        stars: [5, 4, 3, 2, 1],
      };
    let inputs = list
      .map((k) => {
        let v = data[k] ?? "",
          opts = choices[k],
          num = [
            "grade",
            "amount",
            "price",
            "size",
            "wage",
            "discount",
            "repeat",
            "speaking",
            "reading",
            "listening",
            "writing",
          ].includes(k),
          type = num
            ? "number"
            : k === "password"
              ? "password"
              : k === "attachment"
                ? "file"
                : ["deadline", "start", "end"].includes(k)
                  ? "datetime-local"
                  : "text";
        let control = opts
          ? `<select name="${k}" required>${opts
              .map((x) => {
                let val =
                  k === "language"
                    ? x === "English"
                      ? "en"
                      : "ru"
                    : x.id || x;
                return `<option value="${val}" ${val == v ? "selected" : ""}>${k === "stars" ? "★".repeat(x) : E(x.name || t(x))}</option>`;
              })
              .join("")}</select>`
          : k === "description"
            ? `<textarea name="${k}" rows="3" required>${E(v)}</textarea>`
            : `<input name="${k}" type="${type}" ${k === "attachment" ? "" : `value="${E(k === "deadline" ? (String(v).length === 10 ? v + "T23:59" : String(v).slice(0, 16)) : v)}"`} ${!["comment", "attachment"].includes(k) ? "required" : ""} ${num ? `min="${["amount", "size", "repeat"].includes(k) ? 1 : 0}" max="${["price", "amount", "wage"].includes(k) ? 1000000000 : k === "repeat" ? 52 : 100}"` : ""} ${k === "password" ? 'autocomplete="new-password"' : ""}>`;
        return `<label>${t(k)[0].toUpperCase() + t(k).slice(1)}${control}</label>`;
      })
      .join("");
    modal(
      t(a) + (a === "vote" ? " · " + t("anonymous") : ""),
      `<form id="action" hx-post="${url()}" hx-swap="none" ${a === "homework" ? 'hx-encoding="multipart/form-data"' : ""} data-loading-form="1"><input type="hidden" name="action" value="${a}"><input type="hidden" name="id" value="${id}">${["payment", "paid", "lead", "homework"].includes(a) ? `<input type="hidden" name="request_id" value="${crypto.randomUUID()}">` : ""}${inputs || t("confirm")}<div class="error"></div><button type="submit" class="primary"><span>${t(inputs ? "save" : "yes")}</span></button></form>`,
      true,
    );
    htmx.process($("#action"));
  }
  async function refreshPushToggle() {
    const toggle = $("[data-push-toggle]");
    if (!toggle || !window.erpPush) return;
    const dot = toggle.querySelector(".pushDot");
    const label = toggle.querySelector("[data-push-label]");
    const st = await window.erpPush.getState();
    if (!st.supported) {
      toggle.disabled = true;
      if (label) label.textContent = t("pushUnsupported");
      return;
    }
    if (st.permission === "denied") {
      toggle.disabled = true;
      if (dot) dot.className = "pushDot blocked";
      if (label) label.textContent = t("pushBlocked");
      return;
    }
    toggle.disabled = false;
    toggle.dataset.subscribed = st.subscribed ? "1" : "0";
    if (dot) dot.className = st.subscribed ? "pushDot on" : "pushDot";
    if (label)
      label.textContent = st.subscribed
        ? t("pushEnabled") + " · " + t("disablePush")
        : t("enablePush");
  }
  function profile(id) {
    let s = by("students", id),
      u = s || by("teachers", id) || me;
    let info = s
      ? {
          group: name("groups", s.group),
          score: s.score,
          ...(me.role === "superadmin" || id == me.id
            ? {
                phone: E(s.phone),
                balance: sum(s.balance),
                discount: s.discount,
                due: date(s.due),
                quote: sum(s.quote),
              }
            : {}),
        }
      : {
          weightedRating: Number(u.rating ?? 0).toFixed(2),
          rawRating: Number(u.raw_rating ?? 0).toFixed(2),
          reviewsCount: u.reviews ?? 0,
          groups: db.groups.filter((g) => g.teacher_id == id).length,
        };
    modal(
      E(u.name),
      Object.entries(info)
        .map(
          ([k, v]) =>
            `<div class="row"><span class="muted">${t(k)}</span>${v}</div>`,
        )
        .join("") +
        (id == me.id
          ? `<button type="button" class="plain" data-push-toggle="1"><span class="pushDot"></span><span data-push-label>${t("enablePush")}</span></button>`
          : "") +
        (!s && db.teacher_reviews?.some((r) => r.teacher_id == id)
          ? `<h3>${t("recentReviews")}</h3>` +
            reviewsList(db.teacher_reviews.filter((r) => r.teacher_id == id))
          : "") +
        (admin && s
          ? `<div class="chip">${act("move", s.id)}${act("discount", s.id)}${act("issue", s.id)}${btn("form:payment::" + id, t("payment"), "primary")}</div>`
          : ""),
    );
    if (id == me.id) refreshPushToggle();
  }
  function go(p) {
    page = p;
    query = filter = "";
    limit = 60;
    if (innerWidth <= 1100) document.body.classList.remove("compact");
    render();
    window.scrollTo(0, 0);
  }
  function toast(message, kind = "") {
    $(".toast")?.remove();
    let d = document.createElement("div");
    d.className = "toast" + (kind ? " " + kind : "");
    d.textContent = message;
    root.append(d);
    setTimeout(() => d.remove(), 2800);
  }
  const csrf = () =>
    document.cookie
      .split("; ")
      .find((s) => s.startsWith("csrftoken="))
      ?.slice(10) || "";
  function result(data) {
    busy = false;
    if (data.error) {
      let msg = t(data.error);
      if ($(".error")) $(".error").textContent = msg;
      else toast(msg);
      return;
    }
    const submittedAction = $("#action input[name=action]")?.value;
    // The endpoint returns the complete committed state as JSON. hx-swap is
    // intentionally none, so apply that state and remove the modal ourselves
    // in this same afterRequest tick instead of waiting for another request.
    close();
    set(data);
    render();
    toast(submittedAction === "attended" ? t("confirmed") : t("saved"), "success");
  }
  function find() {
    let term = $("#search").value.toLowerCase();
    let list = [];
    for (let k of ["students", "teachers", "groups", "leads"])
      for (let s of db[k] || []) {
        if ((s.name + " " + (s.phone || "")).toLowerCase().includes(term))
          list.push(
            btn(
              (k === "groups"
                ? "group:"
                : k === "leads"
                  ? "lead:"
                  : "person:") + s.id,
              E(s.name) + `<small>${t(k)}</small>`,
            ),
          );
      }
    $(".searchResults").innerHTML = list.slice(0, 30).join("") || empty();
  }
  function settings() {
    modal(
      t("settings"),
      btn(
        "lang",
        icon("languages") + t("language") + " · " + lang.toUpperCase(),
        "plain",
      ) +
        btn(
          "theme",
          icon("moon") + t("theme") + " · " + t(dark ? "yes" : "no"),
          "plain",
        ) +
        `<button type="button" class="plain" data-push-toggle="1"><span class="pushDot"></span><span data-push-label>${t("enablePush")}</span></button>` +
        (me.role === "superadmin" ? add("admin") : "") +
        btn("logout", t("logout"), "plain"),
    );
    refreshPushToggle();
  }
  function navigateActionUrl(targetUrl) {
    if (!targetUrl) return;
    if (targetUrl.startsWith("#rate-lesson:")) {
      action("rate-lesson:" + targetUrl.split(":")[1]);
      return;
    }
    const clean = targetUrl.replace(/^#/, "");
    if (clean) go(clean);
  }
  async function action(value, el) {
    let [a, k, id, extra] = value.split(":");
    switch (a) {
      case "menu":
        document.body.classList.toggle("compact");
        break;
      case "go":
        go(k);
        break;
      case "profile":
        menu(el, [
          ["person:" + me.id, t("profile"), "user-round"],
          ["settings", t("settings"), "settings"],          ["logout", t("logout"), "log-out"],
        ]);
        break;
      case "manage":
        if (!admin) return;
        modal(t("setup"), `<p class="muted">${t("steps")}</p><div class="steps">` +
          ["teacher","room","group","lesson","student","payment"].map((key,i)=>btn("form:"+key,`<b>${i+1}</b>${t(key)}${icon("plus")}`,"plain")).join("") + "</div>" +
          (me.role==="superadmin" ? `<h3>${t("access")}</h3>`+add("admin")+btn("go:audit",icon("history")+t("audit"),"plain") : ""));
        break;
      case "settings":
        settings();
        break;
      case "logout":
        await fetch("/logout", {
          method: "POST",
          headers: { "X-CSRFToken": csrf() },
        });
        location.reload();
        break;
case "lang":
        menu(
          el,
          ["uz", "ru", "en"].map((l, i) => [
            "locale:" + l,
            ["O‘zbekcha", "Русский", "English"][i],
            null,
            l === lang,
          ]),
        );
        break;
      case "locale":
        lang = localStorage.lang = k;
        render();
        break;
      case "theme":
        dark = !dark;
        localStorage.dark = dark;
        render();
        break;
      case "period":
        menu(
          el,
          [7, 30, 365].map((n) => [
            "range:" + n,
            t("period" + n),
            null,
            n === period,
          ]),
        );
        break;
      case "range":
        period = +k;
        interval = period === 365 ? "monthly" : "daily";
        render();
        break;
      case "interval":
        menu(
          el,
          (period === 365
            ? ["monthly", "weekly"]
            : period === 7
              ? ["daily"]
              : ["daily", "weekly"]
          ).map((i) => ["int:" + i, t(i), null, i === interval]),
        );
        break;
      case "int":
        interval = k;
        render();
        break;
      case "quick":
        menu(
          el,
          ["payment", "student", "lead", "group", "lesson", "teacher"].map(
            (v, i) => [
              "form:" + v,
              t(v),
              [
                "wallet",
                "graduation-cap",
                "contact-round",
                "layers-3",
                "calendar-days",
                "user-round",
              ][i],
            ],
          ),
        );
        break;
      case "options":
        menu(el, [
          ["go:payments", t("payments"), "wallet"],
          ["form:payment", t("add"), "plus"],
        ]);
        break;
      case "person":
        profile(k);
        break;
      case "group":
        modal(
          name("groups", k),
          rankings(db.students.filter((s) => s.group == k)),
        );
        break;
      case "lead":
        query = by("leads", k).name;
        page = "leads";
        filter = "";
        render();
        break;
      case "search":
        modal(
          t("search"),
          '<input id="search" type="search"><div class="searchResults"></div>',
        );
        find();
        break;
      case "notifications":
        modal(
          t("notifications"),
          `<div id="notif-host" hx-get="/partials/notifications" hx-trigger="load" hx-swap="innerHTML"><div class="skelBlock bg-slate-200 dark:bg-zinc-800 animate-pulse"></div></div>` +
            (admin && db.tasks?.some((o) => !o.done)
              ? `<h3>${t("tasks")}</h3>` +
                db.tasks
                  .filter((o) => !o.done)
                  .slice(0, 4)
                  .map((o) =>
                    btn(
                      "go:tasks",
                      t(o.kind) + " · " + name("leads", o.lead_id),
                      "tab",
                    ),
                  )
                  .join("")
              : ""),
        );
        if (typeof htmx !== "undefined" && htmx.process) {
          htmx.process($(".modal"));
        }
        break;
      case "rate-lesson":
        modal(
          t("rateLesson") + " · " + t("anonymous"),
          `<div id="rate-lesson-box" hx-get="/partials/rate-lesson/${k}" hx-trigger="load" hx-swap="outerHTML"><div class="skelBlock bg-slate-200 dark:bg-zinc-800 animate-pulse"></div></div>`,
        );
        if (typeof htmx !== "undefined" && htmx.process) {
          htmx.process($(".modal"));
        }
        break;
      case "prev":
      case "next":
      case "today":
        day = a === "today" ? db.today : shift(day, a === "prev" ? -1 : 1);
        render();
        break;
      case "more":
        limit += 60;
        fill();
        break;
      case "form":
        form(k, id, extra);
        break;
      case "delete_group":
      case "delete_student":
      case "delete_teacher":
      case "send":
        if (busy) return;
        if (a.startsWith("delete_") && !window.confirm(t("confirmDelete"))) return;
        busy = true;
        if (el) {
          el.disabled = true;
          el.dataset.wasDisabled = "1";
        }
        try {
          let r = await fetch(url(), {
            method: "POST",
            body: new URLSearchParams({ action: k, id }),
            headers: { "X-CSRFToken": csrf() },
          });
          if (r.redirected) return location.replace("/");
          const payload = await r.json();
          if (!r.ok) throw new Error(payload.error || "failed");
          result(payload);
        } catch {
          busy = false;
          if (el) {
            el.disabled = false;
            delete el.dataset.wasDisabled;
          }
          toast(t("failed"));
        }
        break;
    }
  }
  document.addEventListener("click", async (e) => {
    const star = e.target.closest("[data-rating-choice]");
    if (star) {
      const picker = star.closest("[data-rating-picker]");
      const value = Number(star.dataset.ratingChoice);
      picker.querySelector("[data-rating-value]").value = value;
      picker.querySelectorAll("[data-rating-choice]").forEach((item) => {
        const selected = Number(item.dataset.ratingChoice) <= value;
        item.textContent = selected ? "★" : "☆";
        item.classList.toggle("is-selected", selected);
        item.setAttribute("aria-checked", Number(item.dataset.ratingChoice) === value ? "true" : "false");
      });
      picker.closest("form")?.querySelector("[data-rating-error]")?.setAttribute("hidden", "");
      return;
    }
    let pushBtn = e.target.closest("[data-push-toggle]");
    if (pushBtn && window.erpPush) {
      pushBtn.disabled = true;
      const st = await window.erpPush.getState();
      if (st.subscribed) {
        await window.erpPush.unsubscribe();
      } else {
        const res = await window.erpPush.subscribe(db.vapid_public_key);
        if (!res.ok && res.reason === "denied") toast(t("pushBlocked"));
      }
      await refreshPushToggle();
      return;
    }
    let notifBtn = e.target.closest(".notifItem");
    if (notifBtn) {
      const nid = notifBtn.dataset.notifId;
      const actionUrl = notifBtn.dataset.actionUrl;
      if (nid) {
        fetch(`/api/notifications/${nid}/read`, {
          method: "POST",
          headers: { "X-CSRFToken": csrf() },
        })
          .then((r) => r.json())
          .then((d) => {
            if (typeof d.unread_count === "number") {
              db.unread_notifications = d.unread_count;
              notifBtn.classList.remove("unread");
              notifBtn.querySelector(".unreadDot")?.remove();
              syncNotificationBell();
            }
          })
          .catch(() => null);
      }
      close();
      if (actionUrl) navigateActionUrl(actionUrl);
      return;
    }
    let b = e.target.closest("[data-a]");
    if (!e.target.closest(".menu")) $(".menu")?.remove();
    if (e.target.classList.contains("backdrop")) close();
    if (!b) return;
    if (b.dataset.a === "close") close();
    else action(b.dataset.a, b);
    if (b.closest(".menu")) b.closest(".menu").remove();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") close();
    if (db && (e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      action("search");
    }
  });
  document.addEventListener("input", (e) => {
    if (e.target.id === "filter") {
      query = e.target.value;
      if (page === "homework") {
        const term = query.toLowerCase();
        $$("#hw-board .hwCard").forEach((card) => {
          card.style.display = card.textContent.toLowerCase().includes(term)
            ? ""
            : "none";
        });
        return;
      }
      limit = 60;
      fill();
    }
    if (e.target.id === "search") find();
  });
  document.addEventListener("change", (e) => {
    if (e.target.id === "status") {
      filter = e.target.value;
      fill();
    }
    if (e.target.id === "day" && e.target.value) {
      day = e.target.value;
      fill();
    }
  });
  document.addEventListener("htmx:configRequest", (e) => {
    e.detail.headers["X-CSRFToken"] = csrf();
  });
  document.addEventListener("htmx:beforeRequest", (e) => {
    const form = e.detail.elt;
    if (form?.matches(".rateForm") && !form.querySelector("[data-rating-value]")?.value) {
      e.preventDefault();
      form.querySelector("[data-rating-error]")?.removeAttribute("hidden");
      return;
    }
    if (e.detail.elt?.id !== "action") return;
    if (busy) {
      e.preventDefault();
      return;
    }
    busy = true;
    if ($("#action button")) $("#action button").disabled = true;
  });
  document.addEventListener("htmx:afterRequest", (e) => {
    if (
      e.detail.elt?.id === "notif-host" ||
      e.detail.elt?.id === "notif-panel"
    ) {
      refreshPushToggle();
    }
    // HTMX may report either the form or its submitter as `detail.elt`.
    // Resolve the owning form from both the event detail and event target.
    const actionForm = e.detail.elt?.closest?.("#action") ||
      (e.target instanceof Element ? e.target.closest("#action") : null);
    if (!actionForm) return;
    busy = false;
    if ($("#action button")) {
      $("#action button").disabled = false;
      window.erpSetFormLoading?.($("#action"), false);
    }
    if (
      e.detail.xhr.responseURL &&
      new URL(e.detail.xhr.responseURL).pathname === "/"
    ) {
      location.replace("/");
      return;
    }
    try {
      const response = e.detail.xhr;
      if (response.status !== 200) {
        console.error("ERP action failed", response.status, response.responseText);
        toast(t("failed"));
        return;
      }
      const payload = JSON.parse(response.responseText);
      const form = actionForm;
      const actionName = form.querySelector('[name="action"]')?.value;
      const leadId = form.querySelector('[name="id"]')?.value;
      if (!payload.error) {
        if (actionName === "attended") {
          // The successful POST is authoritative; update the matching row
          // immediately even if a stale/incomplete state snapshot is returned.
          close();
          const lead = payload.leads?.find((item) => String(item.id) === String(leadId));
          if (!lead) {
            console.error("ERP response is missing the updated lead", leadId, payload);
            fetch(url(), { cache: "no-store" }).then((r) => r.json()).then((fresh) => { set(fresh); render(); toast(t("confirmed"), "success"); }).catch((error) => { console.error(error); toast(t("failed")); });
            return;
          }
          lead.status = "attended";
          set(payload);
          render();
          toast(t("confirmed"), "success");
          return;
        }
        result(payload);
      } else {
        result(payload);
      }
    } catch (error) {
      console.error("Could not process ERP action response", error);
      toast(t("failed"));
    }
  });
  document.addEventListener("erp:refresh", async () => {
    try {
      const r = await fetch(url(), { cache: "no-store" });
      if (r.ok && !r.redirected) {
        set(await r.json());
        if (page === "home" || (student && page === "tests")) render();
      }
    } catch {}
  });
  if (typeof window !== "undefined" && window.addEventListener) {
    window.addEventListener("erp:push-navigate", (e) => {
      if (e.detail?.url) navigateActionUrl(e.detail.url);
    });
  }
  try {
    await Promise.all(scripts);
    set(await initial);
    render();
    if (location.hash) navigateActionUrl(location.hash);
    let checking=false, offline=false;
    const fingerprint = ({now, ...rest}) => JSON.stringify(rest);
    async function refresh() {
      if(checking || busy || document.hidden || !(page==="home" || (student && page==="tests"))) return;
      checking=true;
      const before=db;
      try {
        const response=await fetch(url(),{cache:"no-store",signal:AbortSignal.timeout(12000)});
        if(response.redirected) return location.replace("/");
        if(!response.ok) throw Error();
        const data=await response.json();
        if(!data.me) throw Error();
        if(before!==db || busy) return;
        if(data.me.id!==me.id || data.me.role!==me.role) return location.reload();
        offline=false;
        if(!$(".backdrop,.menu") && (page==="home" || (student && page==="tests")) && fingerprint(data)!==fingerprint(db)) {set(data); render();}
      } catch {offline=true;}
      finally {
        checking=false;
        const el=$(".live");
        if(el){el.classList.toggle("offline",offline); el.textContent=t(offline?"stale":"live");}
      }
    }
    setInterval(refresh, 3000);
    document.addEventListener("visibilitychange",refresh);
  } catch (err) {
    console.error(err);
    root.innerHTML = `<div class="loading"><button onclick="location.reload()">${t("failed")} ↻</button></div>`;
  }
})();
