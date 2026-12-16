const expenseDates = document.querySelectorAll(".expense-activity .date time");
const dateFormat = new Intl.DateTimeFormat(undefined, {
  month: "short",
  day: "numeric",
  year: "numeric",
  timeZone: "UTC",
});
for (const time of expenseDates) {
  const date = new Date(time.dateTime + "T00:00:00Z");
  if (!Number.isNaN(date.valueOf())) time.textContent = dateFormat.format(date);
}

const amount = document.querySelector(".expense-editor #amount");
if (amount) setupExpenseEditor(amount);

function setupExpenseEditor(amountField) {
  const form = amountField.form;
  const button = form.querySelector('button[type="submit"]');
  const day = form.elements.expense_date;
  const method = form.elements.split_type;
  const modes = form.querySelector(".modes");
  const people = [...form.querySelectorAll(".person")];
  const splitTotal = form.querySelector(".split-total");
  const totalOutput = form.querySelector("#split-total");
  const progress = form.querySelector("#split-progress");
  const maximum = 2n ** 63n - 1n;
  const locked = button.disabled;

  if (day.hasAttribute("data-local-today")) {
    const now = new Date();
    day.value = new Date(now.getTime() - now.getTimezoneOffset() * 60000)
      .toISOString().slice(0, 10);
  }

  form.querySelector(".split-details summary").hidden = true;
  for (const hint of form.querySelectorAll(".members small[data-mode]")) hint.hidden = true;
  for (const [index, label] of ["Equal", "Exact", "%", "Shares"].entries()) {
    const choice = document.createElement("button");
    choice.type = "button";
    choice.textContent = label;
    choice.setAttribute("aria-label", method.options[index].text);
    choice.disabled = locked;
    choice.onclick = () => {
      method.selectedIndex = index;
      method.dispatchEvent(new Event("change", { bubbles: true }));
    };
    modes.append(choice);
  }
  // Labels still identify the keyboard-operable replacement after the select is hidden.
  modes.hidden = false;
  method.hidden = true;

  function units(raw, shares = false) {
    const value = raw.trim();
    const format = shares ? /^[0-9]{1,19}$/ : /^(?:[0-9]{1,17}(?:\.[0-9]{1,2})?|\.[0-9]{1,2})$/;
    if (!format.test(value)) return null;
    const [whole, fraction = ""] = value.split(".");
    return shares ? BigInt(whole) : BigInt(whole || "0") * 100n + BigInt(fraction.padEnd(2, "0"));
  }

  function decimal(hundredths) {
    return `${hundredths / 100n}.${(hundredths % 100n).toString().padStart(2, "0")}`;
  }

  for (const person of people) {
    const stepper = person.querySelector('[data-mode="shares"]');
    const input = stepper.querySelector("input");
    stepper.classList.add("stepper");
    stepper.querySelector(".split-unit").hidden = true;
    for (const delta of [-1n, 1n]) {
      const step = document.createElement("button");
      step.type = "button";
      step.textContent = delta < 0n ? "−" : "+";
      const name = person.querySelector(".member").textContent.trim();
      step.setAttribute("aria-label", `${delta < 0n ? "Decrease" : "Increase"} shares for ${name}`);
      step.onclick = () => {
        const value = units(input.value, true);
        if (value === null || value + delta < 1n || value + delta > maximum) return;
        input.value = String(value + delta);
        input.dispatchEvent(new Event("input", { bubbles: true }));
      };
      if (delta < 0n) stepper.prepend(step);
      else stepper.append(step);
    }
  }

  function updateSplit() {
    const mode = method.value;
    const exact = mode === "exact";
    const percent = mode === "percentage";
    const shares = mode === "shares";
    const total = units(amountField.value);
    const usableTotal = total !== null && total > 0n && total <= maximum;
    const target = percent ? 10000n : total;
    const selected = [];
    for (const [index, choice] of [...modes.children].entries()) {
      choice.setAttribute("aria-pressed", String(index === method.selectedIndex));
    }
    for (const person of people) {
      const member = person.querySelector('input[type="checkbox"]');
      for (const portion of person.querySelectorAll(".portion")) {
        const input = portion.querySelector("input");
        portion.hidden = !member.checked || portion.dataset.mode !== mode;
        // Excluded drafts stay in the editor and never leave the browser.
        input.disabled = portion.hidden || locked;
        if (portion.classList.contains("stepper")) {
          const weight = units(input.value, true);
          const [decrease, increase] = portion.querySelectorAll("button");
          decrease.disabled = input.disabled || weight === null || weight <= 1n;
          increase.disabled = input.disabled || weight === null || weight >= maximum;
        }
      }
      const output = person.querySelector(".allocation");
      output.hidden = !member.checked || exact;
      if (!member.checked) continue;
      const input = person.querySelector(`.portion[data-mode="${mode}"] input`);
      const weight = input ? units(input.value, shares) : 1n;
      selected.push({ id: member.value, output, weight });
      output.value = "—";
    }

    const sum = selected.reduce((current, person) => current + (person.weight ?? 0n), 0n);
    splitTotal.hidden = !(exact || percent);
    if (!splitTotal.hidden) {
      const format = percent ? value => decimal(value).replace(/\.00$/, "") + "%" : value => "$" + decimal(value);
      totalOutput.value = format(sum) + " / " + (target === null ? "—" : format(target));
      progress.max = Number(target > 0n ? target : 1n);
      progress.value = Number(sum);
    }

    // Only a preview. The API validates and calculates every saved allocation.
    const complete = usableTotal && sum > 0n &&
      selected.every(({ weight }) => weight !== null && (!shares || weight > 0n) && weight <= maximum);
    if (!complete || exact || (percent && sum !== target)) return;
    allocateExpensePreview(total, selected, sum);
    for (const person of selected) person.output.value = "$" + decimal(person.cents);
  }

  method.addEventListener("change", () => {
    const warning = document.querySelector(".expense-editor [role=alert]");
    if (warning && !locked) warning.hidden = true;
  });
  form.addEventListener("input", updateSplit);
  form.addEventListener("change", updateSplit);
  updateSplit();

  amountField.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.isComposing) {
      event.preventDefault();
      if (amountField.reportValidity()) form.elements.description.focus();
    }
  });

  form.addEventListener("submit", (event) => {
    if (button.disabled) {
      event.preventDefault();
      return;
    }
    button.disabled = true;
    button.textContent = "Saving…";
  });

  window.addEventListener("pageshow", (event) => {
    if (event.persisted) window.location.replace(location.href);
  });
}

function allocateExpensePreview(total, selected, sum) {
  let remaining = total;
  for (const person of selected) {
    const weighted = total * person.weight;
    person.cents = weighted / sum;
    person.remainder = weighted % sum;
    remaining -= person.cents;
  }
  selected.sort((a, b) => a.remainder === b.remainder
    ? (a.id < b.id ? -1 : 1)
    : (a.remainder > b.remainder ? -1 : 1));
  for (const [index, person] of selected.entries()) {
    person.cents += index < remaining ? 1n : 0n;
  }
}
