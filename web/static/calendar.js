(() => {
  const d = document;
  const q = (selector) => document.querySelector(selector);
  const add = (parent, markup) =>
    parent.insertAdjacentHTML("beforeend", markup);
  const icon = (path, size = 17) =>
    '<svg aria-hidden="true" width="' +
    size +
    '" height="' +
    size +
    '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="' +
    path +
    '"/></svg>';
  const months =
    "January February March April May June July August September October November December".split(
      " ",
    );
  // The Date constructor treats years 1 through 99 as 1901 through 1999.
  function calendarDate(year, month, day) {
    const date = new Date(0);
    date.setUTCFullYear(year, month - 1, day);
    return date;
  }
  function openCalendar(unit, initial, min, max, commit) {
    const [initialYear, initialMonth, initialDay] = initial;
    let [year, month] = initial,
      view = unit,
      first = year - 5;
    add(
      d.body,
      '<dialog class="datePanel"  aria-labelledby="dateTitle"><div class="dialogHead"><h2 id="dateTitle"></h2><button class="closeDate" aria-label="Close">✕</button></div><div class="dateHead"><button class="prev">' +
        icon("M15 6l-6 6 6 6") +
        '</button><button class="range"></button><button class="next">' +
        icon("M9 6l6 6-6 6") +
        '</button></div><div class="dateGrid"></div></dialog>',
    );
    const panel = q(".datePanel"),
      grid = q(".dateGrid"),
      prev = q(".prev"),
      next = q(".next"),
      range = q(".range");
    q(".closeDate").onclick = () => panel.close();
    panel.onclose = () => panel.remove();
    function finish(day) {
      panel.close();
      commit(year, month, day);
    }
    function draw(focus = false) {
      const years = view === "year",
        days = view === "day";
      first = Math.max(min, Math.min(max - 11, first));
      q("#dateTitle").textContent = days
        ? "Expense date"
        : years
          ? "Choose year"
          : "Choose month";
      range.textContent = days
        ? months[month - 1] + " " + year
        : years
          ? first + " – " + (first + 11)
          : String(year);
      range.disabled = unit === "year";
      range.setAttribute(
        "aria-label",
        unit === "year"
          ? range.textContent
          : (days ? "Choose month" : years ? "Back to months" : "Choose year") +
              ", " +
              range.textContent,
      );
      prev.disabled = years
        ? first === min
        : year === min && (!days || month === 1);
      next.disabled = years
        ? first + 11 === max
        : year === max && (!days || month === 12);
      const step = years ? "12 years" : days ? "month" : "year";
      prev.setAttribute("aria-label", "Previous " + step);
      next.setAttribute("aria-label", "Next " + step);
      grid.replaceChildren();
      grid.classList.toggle("days", days);
      if (days)
        for (const name of ["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"])
          add(grid, "<span>" + name + "</span>");
      const count = days ? calendarDate(year, month + 1, 0).getUTCDate() : 12;
      for (let j = 0; j < count; j++) {
        const b = d.createElement("button");
        b.textContent = days
          ? j + 1
          : years
            ? first + j
            : months[j].slice(0, 3);
        if (days && !j)
          b.style.gridColumnStart =
            calendarDate(year, month, 1).getUTCDay() + 1;
        b.setAttribute(
          "aria-label",
          days
            ? months[month - 1] + " " + (j + 1) + ", " + year
            : years
              ? String(first + j)
              : months[j] + " " + year,
        );
        b.setAttribute(
          "aria-pressed",
          days
            ? year === initialYear &&
                month === initialMonth &&
                j + 1 === initialDay
            : years
              ? first + j === year
              : j + 1 === month,
        );
        b.onclick = () => {
          if (days) return finish(j + 1);
          if (years) year = first + j;
          else month = j + 1;
          if (view === unit) return finish();
          view = years ? "month" : "day";
          draw(true);
        };
        grid.append(b);
      }
      if (focus)
        (
          grid.querySelector("[aria-pressed=true]") ||
          grid.querySelector("button")
        ).focus();
    }
    range.onclick = () => {
      view = view === "month" ? "year" : "month";
      first = year - 5;
      draw(true);
    };
    function move(delta) {
      if (view === "year") first += 12 * delta;
      else if (view === "month") year += delta;
      else {
        const date = calendarDate(year, month + delta, 1);
        year = date.getUTCFullYear();
        month = date.getUTCMonth() + 1;
      }
      draw();
    }
    prev.onclick = () => move(-1);
    next.onclick = () => move(1);
    panel.showModal();
    draw(true);
  }
  const today = new Date();
  const thisYear = today.getFullYear(),
    thisMonth = today.getMonth() + 1;
  const pad = (n) => String(n).padStart(2, "0");
  function enhanceDay(input) {
    const trigger = d.createElement("button");
    trigger.type = "button";
    trigger.className = "chooseDay";
    trigger.id = "dateTrigger";
    trigger.setAttribute("aria-haspopup", "dialog");
    const label = input.labels[0];
    input.hidden = true;
    input.before(trigger);
    label.htmlFor = trigger.id;
    function displayDate() {
      const [year, month, day] = input.value.split("-").map(Number);
      const dateLabel = input.value
        ? months[month - 1].slice(0, 3) + " " + day + ", " + year
        : "Choose date";
      trigger.setAttribute("aria-label", "Expense date, " + dateLabel);
      trigger.innerHTML = icon("M4 5h16v16H4zM4 10h16M8 3v4M16 3v4");
      trigger.append(dateLabel);
    }
    trigger.onclick = () =>
      openCalendar(
        "day",
        input.value
          ? input.value.split("-").map(Number)
          : [thisYear, thisMonth, today.getDate()],
        1,
        9999,
        (year, month, day) => {
          input.value = [
            String(year).padStart(4, "0"),
            pad(month),
            pad(day),
          ].join("-");
          input.dispatchEvent(new Event("change", { bubbles: true }));
        },
      );
    input.addEventListener("change", displayDate);
    displayDate();
  }
  function enhancePeriods(filters) {
    const month = filters.querySelector("[name=month]"),
      year = filters.querySelector("[name=year]");
    const allTime = filters.querySelector("a");
    const picker = d.createElement("div");
    picker.className = "periodPick";
    filters.prepend(picker);
    const selected = month.value ? "month" : year.value ? "year" : "all";
    const [y, m] = month.value.split("-").map(Number);
    const startYear = Math.max(
      Number(year.min),
      Math.min(Number(year.max), y || Number(year.value) || thisYear),
    );
    for (const unit of ["all", "month", "year"]) {
      const choice = d.createElement("button");
      choice.type = "button";
      choice.setAttribute("aria-pressed", selected === unit);
      picker.append(choice);
      if (unit === "all") {
        choice.textContent = "All time";
        choice.onclick = () => allTime.click();
        allTime.hidden = true;
        continue;
      }
      const field = unit === "month" ? month : year;
      field.form.hidden = true;
      choice.textContent =
        unit === "year"
          ? year.value || "Year"
          : month.value
            ? months[m - 1].slice(0, 3) + " " + y
            : "Month";
      choice.setAttribute("aria-haspopup", "dialog");
      choice.onclick = () =>
        openCalendar(
          unit,
          [startYear, m || thisMonth],
          Number(year.min),
          Number(year.max),
          (newYear, newMonth) => {
            field.value =
              unit === "month"
                ? newYear + "-" + pad(newMonth)
                : String(newYear);
            field.form.requestSubmit();
          },
        );
    }
  }
  document.addEventListener("DOMContentLoaded", () => {
    if (
      typeof HTMLDialogElement === "undefined" ||
      !HTMLDialogElement.prototype.showModal
    )
      return;
    const day = q("input[type=date][name=expense_date]");
    if (day) enhanceDay(day);
    const filters = q(".dashboard .filters");
    if (filters) enhancePeriods(filters);
  });
})();
