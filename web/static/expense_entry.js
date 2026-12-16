const amount = document.querySelector("#amount");
const form = amount.form;
const button = form.querySelector("button");

amount.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.isComposing) {
    event.preventDefault();
    if (amount.reportValidity()) form.elements.description.focus();
  }
});

form.addEventListener("submit", (event) => {
  if (button.disabled) {
    event.preventDefault();
    return;
  }
  const now = new Date();
  const local = new Date(now.getTime() - now.getTimezoneOffset() * 60000);
  form.elements.expense_date.value = local.toISOString().slice(0, 10);
  button.disabled = true;
  button.textContent = "Adding…";
});

window.addEventListener("pageshow", (event) => {
  if (event.persisted) window.location.replace(location.pathname);
});
