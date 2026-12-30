// QEF page behaviour: table search and re-opening the Create Quiz pop-up.

// Re-open the pop-up when the server sent the form back with errors.
const createModal = document.getElementById("create-quiz-modal");
if (createModal && createModal.dataset.openOnLoad === "true") {
  bootstrap.Modal.getOrCreateInstance(createModal).show();
}

// Disable a pop-up's submit button (Create, Import) after the first click, so a double-click
// can't send the form twice. (The server also handles that case; this just avoids the confusing error.)
document.querySelectorAll("form.qef-modal").forEach((form) => {
  const submitButton = form.querySelector('button[type="submit"]');
  if (!submitButton) return;
  form.addEventListener("submit", () => {
    form.dataset.submitting = "true";
    submitButton.disabled = true;
  });
  // Coming back with the browser's Back button can restore the disabled state; turn it on again.
  window.addEventListener("pageshow", () => {
    delete form.dataset.submitting;
    submitButton.disabled = submitButton.id === "qef-upload-submit" && !form.querySelector('[name="quiz_request"]');
  });
});

// Fill the shared Delete pop-up with the row that opened it: where to send the form, and the name to show.
const deleteModal = document.getElementById("delete-quiz-modal");
if (deleteModal) {
  deleteModal.addEventListener("show.bs.modal", (event) => {
    const button = event.relatedTarget;
    deleteModal.querySelector("form").action = button.dataset.deleteUrl;
    // textContent (not innerHTML), so a quiz name can never become HTML.
    deleteModal.querySelector("[data-quiz-name]").textContent = button.dataset.quizName;
  });
}

// Hide table rows whose name doesn't contain the search text. Runs only in the browser.
const searchInput = document.getElementById("qef-search");
const requestRows = document.getElementById("qef-request-rows");

function filterQuizRows() {
  const rows = requestRows.querySelectorAll("tr[data-name]");
  const noMatchRow = document.getElementById("qef-no-match");
  const query = searchInput.value.trim().toLowerCase();
  let shown = 0;
  rows.forEach((row) => {
    const match = row.dataset.name.includes(query);
    row.hidden = !match;
    if (match) shown += 1;
  });
  noMatchRow.hidden = shown > 0 || rows.length === 0;
}

if (searchInput && requestRows) {
  searchInput.addEventListener("input", filterQuizRows);

  const uploadTrigger = document.getElementById("qef-upload-trigger");
  const uploadButton = document.getElementById("qef-upload-button");
  const uploadCount = document.getElementById("qef-upload-count");
  const uploadOptions = document.getElementById("qef-upload-options");
  const uploadSubmit = document.getElementById("qef-upload-submit");
  const delay = 4000;
  let lastState = JSON.stringify(JSON.parse(document.getElementById("qef-list-state").textContent));

  function updateUpload(data) {
    if (uploadSubmit.form.dataset.submitting === "true") return;
    const selected = uploadOptions.querySelector(":checked")?.value;
    const focused = uploadOptions.contains(document.activeElement) ? document.activeElement.value : null;
    uploadOptions.innerHTML = data.upload_choices_html;
    uploadOptions.querySelectorAll('input[name="quiz_request"]').forEach((option) => {
      if (option.value === selected) option.checked = true;
      if (option.value === focused) option.focus({ preventScroll: true });
    });

    const hasChoices = data.upload_count > 0;
    uploadButton.disabled = !hasChoices;
    uploadSubmit.disabled = !hasChoices;
    uploadCount.textContent = data.upload_count;
    uploadCount.classList.toggle("d-none", !hasChoices);
    if (hasChoices) {
      uploadTrigger.removeAttribute("title");
      uploadTrigger.removeAttribute("tabindex");
    } else {
      uploadTrigger.title = "No quizzes are ready yet.";
      uploadTrigger.tabIndex = 0;
    }
  }

  function scheduleUpdate() {
    if (requestRows.querySelector("[data-qef-pending]")) {
      window.setTimeout(updateQuizList, delay);
    }
  }

  async function updateQuizList() {
    if (document.hidden) {
      scheduleUpdate();
      return;
    }
    try {
      const response = await fetch(requestRows.dataset.updatesUrl, { cache: "no-store" });
      if (response.redirected || response.status === 401 || response.status === 403) return;
      if (response.ok) {
        const data = await response.json();
        const state = JSON.stringify(data.state);
        if (state !== lastState) {
          requestRows.innerHTML = data.rows_html;
          filterQuizRows();
          updateUpload(data);
          lastState = state;
        }
      }
    } catch {
      // A temporary connection failure can wait for the next check.
    }
    scheduleUpdate();
  }

  scheduleUpdate();
}
