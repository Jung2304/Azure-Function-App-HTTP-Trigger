const form = document.querySelector("#function-form");
const methodOptions = document.querySelectorAll(".method-option");
const methodBadge = document.querySelector("#method-badge");
const ageField = document.querySelector("#age-field");
const ageInput = document.querySelector("#age");
const nameHelp = document.querySelector("#name-help");
const submitButton = document.querySelector("#submit-button");
const formError = document.querySelector("#form-error");
const statusBadge = document.querySelector("#status-badge");
const httpStatus = document.querySelector("#http-status");
const duration = document.querySelector("#duration");
const contentType = document.querySelector("#content-type");
const responseBody = document.querySelector("#response-body");

let selectedMethod = "GET";

function setMethod(method) {
  selectedMethod = method;
  methodBadge.textContent = method;
  ageField.hidden = method !== "POST";
  ageInput.required = method === "POST";
  nameHelp.textContent =
    method === "GET"
      ? "The value is sent as the Function's name query parameter."
      : "The value is sent in the JSON request body.";

  for (const option of methodOptions) {
    const active = option.dataset.method === method;
    option.classList.toggle("active", active);
    option.setAttribute("aria-pressed", String(active));
  }
}

function setStatus(label, state) {
  statusBadge.textContent = label;
  statusBadge.className = `badge status-badge ${state}`;
}

for (const option of methodOptions) {
  option.addEventListener("click", () => setMethod(option.dataset.method));
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  formError.hidden = true;
  formError.textContent = "";
  submitButton.disabled = true;
  setStatus("Calling", "loading");
  httpStatus.textContent = "—";
  duration.textContent = "—";
  contentType.textContent = "—";
  responseBody.textContent = "Waiting for the Azure Function response…";

  const payload = {
    method: selectedMethod,
    name: form.elements.name.value.trim(),
  };
  if (selectedMethod === "POST") {
    payload.age = Number(form.elements.age.value);
  }

  try {
    const response = await fetch("/api/call", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const result = await response.json();
    if (!response.ok) {
      throw new Error(result.error || `Local UI returned HTTP ${response.status}`);
    }

    httpStatus.textContent = String(result.status);
    duration.textContent = `${result.duration_ms} ms`;
    contentType.textContent = result.content_type || "—";
    responseBody.textContent = result.body || "(empty response)";
    setStatus(
      result.status >= 200 && result.status < 300 ? "Succeeded" : "Failed",
      result.status >= 200 && result.status < 300 ? "success" : "failure",
    );
  } catch (error) {
    httpStatus.textContent = "—";
    responseBody.textContent = error.message || "The request failed.";
    setStatus("Failed", "failure");
  } finally {
    submitButton.disabled = false;
  }
});
