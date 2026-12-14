(() => {
  const forms = document.querySelectorAll("[data-clv-favorite]");
  const emptyFavorites = document.querySelector("[data-clv-empty-favorites]");

  for (const form of forms) {
    const button = form.querySelector("button");
    const star = button.querySelector("i");
    const favorite = form.querySelector("[name=favorite]");
    const error = form.querySelector("[role=alert]");

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (button.disabled) return;

      button.disabled = true;
      error.hidden = true;
      try {
        const response = await fetch(form.getAttribute("action"), {
          method: "POST",
          headers: { Accept: "application/json" },
          body: new FormData(form),
        });
        if (!response.ok || response.redirected) throw new Error("Favorite update failed.");

        const result = await response.json();
        const row = form.closest("[data-clv-favorite-row]");
        if (row && !result.favorite) {
          const list = row.parentElement;
          const nextRow = row.nextElementSibling || row.previousElementSibling;
          row.remove();
          list.hidden = list.childElementCount === 0;
          emptyFavorites.hidden = !list.hidden;
          (nextRow?.querySelector("button") || emptyFavorites).focus();
        } else {
          button.setAttribute("aria-pressed", String(result.favorite));
          star.classList.toggle("fa-solid", result.favorite);
          star.classList.toggle("fa-regular", !result.favorite);
          favorite.value = result.favorite ? "0" : "1";
        }

        if (result.notification_url) {
          document.dispatchEvent(new CustomEvent("badge:earned", { detail: { url: result.notification_url } }));
        }
      } catch {
        error.hidden = false;
      } finally {
        button.disabled = false;
      }
    });
  }

  window.addEventListener("pageshow", (event) => {
    if (event.persisted && (forms.length || emptyFavorites)) {
      window.location.reload();
    }
  });
})();
