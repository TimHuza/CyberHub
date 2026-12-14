(() => {
  const dialogs = [];
  const knownAwardIds = new Set();
  const receipt = document.querySelector("[data-badge-gallery-receipt]");
  const counter = document.querySelector("[data-badge-unread-count]");
  const counterLabel = document.querySelector("[data-badge-unread-label]");

  function updateCounter(count) {
    if (!counter || !counterLabel) return;

    counter.textContent = `+${count}`;
    counter.hidden = count === 0;
    counterLabel.textContent = count ? `${count} new badge${count === 1 ? "" : "s"}` : "";
  }

  async function sendNotification(form, keepalive = false) {
    // The hidden input named "action" shadows the form's action property.
    const url = form.getAttribute("action");
    const response = await fetch(url, { method: "POST", body: new FormData(form), keepalive });
    if (!response.ok) throw new Error("Could not save badge notification.");

    const result = await response.json();
    updateCounter(result.unread_count);
  }

  function showNextDialog() {
    const next = dialogs[0];
    if (next && !next.open) next.showModal();
  }

  function queueDialog(dialog) {
    const form = dialog.querySelector("[data-badge-dismiss]");
    const awardId = form.querySelector("[name=award_id]").value;
    if (knownAwardIds.has(awardId)) return;

    knownAwardIds.add(awardId);
    dialogs.push(dialog);
    if (!dialog.isConnected) document.body.append(dialog);

    const button = form.querySelector("button");
    const error = form.querySelector("[role=alert]");

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (button.disabled) return;

      button.disabled = true;
      error.hidden = true;
      try {
        await sendNotification(form);
        dialog.close();
        dialog.remove();
        dialogs.shift();
        showNextDialog();
      } catch {
        error.hidden = false;
      } finally {
        button.disabled = false;
      }
    });

    dialog.addEventListener("cancel", (event) => {
      event.preventDefault();
      form.requestSubmit();
    });
  }

  document.querySelectorAll("[data-badge-dialog]").forEach(queueDialog);
  showNextDialog();

  document.addEventListener("badge:earned", async (event) => {
    if (!event.detail?.url) return;

    try {
      const response = await fetch(event.detail.url, { mode: "same-origin" });
      if (response.status !== 200 || response.redirected) return;

      const markup = await response.text();
      const fragment = new DOMParser().parseFromString(markup, "text/html");
      const dialog = fragment.querySelector("[data-badge-dialog]");
      if (dialog) {
        queueDialog(dialog);
        showNextDialog();
      }
    } catch {
      // An award remains pending and can appear on the next page.
    }
  });

  if (receipt?.querySelector("[name=award_id]")) {
    // Keep the count visible if saving fails. Reloading the gallery can retry.
    sendNotification(receipt, true).catch(() => {});
  }

  window.addEventListener("pageshow", (event) => {
    if (event.persisted && (knownAwardIds.size || receipt || counter)) {
      window.location.reload();
    }
  });
})();
