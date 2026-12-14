(() => {
    const form = document.getElementById("aster-form");
    const input = form.elements.namedItem("question");
    const send = form.querySelector("button[type='submit']");
    const scrollArea = document.getElementById("aster-scroll");
    const empty = document.getElementById("aster-empty");
    const thread = document.getElementById("aster-thread");
    const pending = document.getElementById("aster-pending");
    const chatNav = document.getElementById("aster-history");
    const chatList = document.getElementById("aster-chat-list");
    const optionsTemplate = document.getElementById("aster-chat-options");
    const chatActions = document.getElementById("aster-chat-actions");
    const renameDialog = document.getElementById("aster-rename-chat");
    const deleteDialog = document.getElementById("aster-delete-chat");
    const chatTitle = document.getElementById("aster-chat-title");
    const deleteTitle = document.getElementById("aster-delete-title");
    const newChat = document.querySelector(".aster-new");
    const status = document.getElementById("aster-status");
    const error = document.getElementById("aster-error");
    let optionsButton;

    scrollArea.scrollTop = scrollArea.scrollHeight;

    const attach = document.getElementById("aster-attach");
    const picker = document.getElementById("aster-picker");
    const sources = document.getElementById("aster-sources");

    // Move each folder with its contents, regardless of the order returned by Note Taker.
    for (const folder of picker.querySelectorAll("details[data-parent]")) {
        const parent = document.getElementById(`aster-folder-${folder.dataset.parent}`);
        if (parent && !folder.contains(parent)) {
            parent.append(folder);
        }
    }

    const boxes = picker.querySelectorAll("input[type=checkbox]");
    function showSources() {
        sources.replaceChildren();
        for (const box of boxes) {
            if (!box.checked) {
                continue;
            }
            const label = box.closest("label");
            const name = label.querySelector("span").cloneNode(true);
            const chip = document.createElement("button");
            chip.type = "button";
            chip.title = `Remove ${name.textContent}`;
            chip.setAttribute("aria-label", chip.title);
            chip.append(label.querySelector("i").cloneNode(true), name, "×");
            chip.addEventListener("click", () => {
                box.checked = false;
                chip.remove();
                attach.focus();
            });
            sources.append(chip);
        }
    }
    showSources();

    attach.addEventListener("click", () => {
        for (const box of boxes) {
            box.defaultChecked = box.checked;
        }
        picker.returnValue = "";
        picker.showModal();
    });
    picker.addEventListener("close", () => {
        if (picker.returnValue === "apply") {
            showSources();
        } else {
            for (const box of boxes) {
                box.checked = box.defaultChecked;
            }
        }
    });

    function addChatOptions(row) {
        const button = optionsTemplate.content.firstElementChild.cloneNode(true);
        button.setAttribute("aria-label", `Actions for ${row.querySelector("a").textContent}`);
        row.append(button);
    }

    for (const row of chatList.children) {
        addChatOptions(row);
    }

    chatList.addEventListener("click", (event) => {
        const button = event.target.closest(".aster-chat-options");
        if (!button) {
            return;
        }
        if (optionsButton && optionsButton !== button && chatActions.matches(":popover-open")) {
            chatActions.hidePopover();
        }
        optionsButton = button;

        const anchor = button.getBoundingClientRect();
        const viewportWidth = document.documentElement.clientWidth;
        const viewportHeight = document.documentElement.clientHeight;
        const rem = parseFloat(getComputedStyle(document.documentElement).fontSize);
        chatActions.style.right = `${Math.max(4, Math.min(viewportWidth - anchor.right, viewportWidth - 9 * rem - 4))}px`;
        const opensAbove = viewportHeight - anchor.bottom < 5.5 * rem;
        chatActions.style.top = opensAbove ? "auto" : `${anchor.bottom + 4}px`;
        chatActions.style.bottom = opensAbove ? `${viewportHeight - anchor.top + 4}px` : "auto";
    });

    chatActions.addEventListener("click", (event) => {
        const action = event.target.closest("[data-chat-action]")?.dataset.chatAction;
        if (!action) {
            return;
        }
        const row = optionsButton.closest(".aster-chat-row");
        const title = row.querySelector("a").textContent;
        const dialog = action === "rename" ? renameDialog : deleteDialog;
        dialog.querySelector("form").action = row.dataset[`${action}Url`];
        dialog.querySelector("[role='alert']").textContent = "";
        chatTitle.value = title;
        deleteTitle.textContent = title;
        chatActions.hidePopover();
        dialog.showModal();
        if (action === "rename") {
            chatTitle.select();
        }
    });

    for (const dialog of [renameDialog, deleteDialog]) {
        const actionForm = dialog.querySelector("form");
        const cancel = dialog.querySelector("[data-close-dialog]");
        const submit = dialog.querySelector("button[type='submit']");
        const actionError = dialog.querySelector("[role='alert']");
        const renaming = dialog === renameDialog;

        cancel.addEventListener("click", () => dialog.close());
        dialog.addEventListener("cancel", (event) => {
            if (submit.disabled) {
                event.preventDefault();
            }
        });
        dialog.addEventListener("close", () => {
            const focusTarget = optionsButton.isConnected
                ? optionsButton : chatList.querySelector(".aster-chat-options") || newChat;
            focusTarget.focus();
        });

        actionForm.addEventListener("submit", async (event) => {
            event.preventDefault();
            if (renaming) {
                chatTitle.value = chatTitle.value.trim();
                if (!chatTitle.reportValidity()) {
                    return;
                }
            }

            const row = optionsButton.closest(".aster-chat-row");
            const link = row.querySelector("a");
            const failure = renaming ? "Could not rename this chat. Please try again."
                : "Could not delete this chat. Please try again.";
            submit.disabled = true;
            cancel.disabled = true;
            actionError.textContent = "";
            try {
                const response = await fetch(actionForm.action, {
                    method: "POST",
                    mode: "same-origin",
                    headers: { Accept: "application/json" },
                    body: new FormData(actionForm),
                });
                if (response.redirected) {
                    throw new Error("Your session has ended. Refresh the page and sign in to continue.");
                }
                if (renaming && response.headers.get("content-type")?.includes("application/json")) {
                    const result = await response.json();
                    if (!response.ok || typeof result.title !== "string") {
                        throw new Error(result.error || failure);
                    }
                    link.textContent = result.title;
                    optionsButton.setAttribute("aria-label", `Actions for ${result.title}`);
                } else if (!renaming && response.status === 204) {
                    if (link.hasAttribute("aria-current")) {
                        window.location.assign(newChat.href);
                        return;
                    }
                    row.remove();
                    chatNav.hidden = chatList.childElementCount === 0;
                } else {
                    throw new Error(failure);
                }
                dialog.close();
            } catch (problem) {
                actionError.textContent = problem instanceof TypeError ? failure : problem.message;
            } finally {
                submit.disabled = false;
                cancel.disabled = false;
            }
        });
    }

    function closeChatActions() {
        if (chatActions.matches(":popover-open")) {
            chatActions.hidePopover();
        }
    }
    chatNav.addEventListener("scroll", closeChatActions);
    window.addEventListener("resize", closeChatActions);

    function setupSidebarResize() {
        const sidebar = document.getElementById("aster-sidebar");
        const handle = document.getElementById("aster-sidebar-resizer");
        const layout = sidebar.parentElement;
        const storageKey = "aster-sidebar-width";
        const styles = getComputedStyle(layout);
        const minimum = parseFloat(styles.getPropertyValue("--aster-sidebar-min"));
        const maximum = parseFloat(styles.getPropertyValue("--aster-sidebar-max"));
        const chatMinimum = parseFloat(styles.getPropertyValue("--aster-chat-min"));
        let preferredWidth = parseFloat(styles.getPropertyValue("--aster-sidebar-width"));
        let rem;
        let availableMaximum;
        let drag;

        try {
            const savedWidth = parseFloat(localStorage.getItem(storageKey));
            if (Number.isFinite(savedWidth)) {
                preferredWidth = Math.max(minimum, Math.min(maximum, savedWidth));
                layout.style.setProperty("--aster-sidebar-width", `${preferredWidth}rem`);
            }
        } catch {
            // Resizing still works when browser storage is disabled.
        }

        function saveWidth() {
            try {
                localStorage.setItem(storageKey, preferredWidth);
            } catch {
                // Keep the current width for this page.
            }
        }

        function updateValue() {
            const width = Math.min(preferredWidth, availableMaximum);
            handle.setAttribute("aria-valuenow", width.toFixed(2));
            handle.setAttribute("aria-valuetext", `${Math.round(width * rem)} pixels wide`);
        }

        function updateBounds() {
            rem = parseFloat(getComputedStyle(document.documentElement).fontSize);
            availableMaximum = Math.max(minimum, Math.min(maximum, layout.clientWidth / rem - chatMinimum));
            handle.setAttribute("aria-valuemin", minimum);
            handle.setAttribute("aria-valuemax", availableMaximum.toFixed(2));
            updateValue();
        }

        function resizeTo(width) {
            const boundedWidth = Math.max(minimum, Math.min(availableMaximum, width));
            if (boundedWidth === Math.min(preferredWidth, availableMaximum)) {
                return;
            }
            preferredWidth = boundedWidth;
            layout.style.setProperty("--aster-sidebar-width", `${preferredWidth}rem`);
            updateValue();
            closeChatActions();
        }

        handle.addEventListener("pointerdown", (event) => {
            if (event.button !== 0 || drag) {
                return;
            }
            event.preventDefault();
            handle.focus({ preventScroll: true });
            handle.setPointerCapture(event.pointerId);
            drag = {
                pointerId: event.pointerId,
                startX: event.clientX,
                startWidth: Math.min(preferredWidth, availableMaximum),
                previousPreference: preferredWidth,
            };
            layout.classList.add("is-resizing");
        });

        handle.addEventListener("pointermove", (event) => {
            if (event.pointerId === drag?.pointerId) {
                resizeTo(drag.startWidth + (event.clientX - drag.startX) / rem);
            }
        });

        handle.addEventListener("lostpointercapture", (event) => {
            if (event.pointerId !== drag?.pointerId) {
                return;
            }
            if (preferredWidth !== drag.previousPreference) {
                saveWidth();
            }
            drag = undefined;
            layout.classList.remove("is-resizing");
        });

        handle.addEventListener("keydown", (event) => {
            const width = Math.min(preferredWidth, availableMaximum);
            const widths = {
                ArrowLeft: width - 1,
                ArrowRight: width + 1,
                Home: minimum,
                End: availableMaximum,
            };
            if (!Object.hasOwn(widths, event.key)) {
                return;
            }
            event.preventDefault();
            resizeTo(widths[event.key]);
            saveWidth();
        });

        window.addEventListener("resize", updateBounds);
        updateBounds();
        handle.hidden = false;
    }

    setupSidebarResize();

    function selectChat(result) {
        const url = result.conversation_url;
        form.action = url;
        if (window.location.pathname !== url) {
            window.history.replaceState(null, "", url);
        }

        let activeLink;
        for (const link of chatList.querySelectorAll("a")) {
            link.removeAttribute("aria-current");
            if (link.getAttribute("href") === url) {
                activeLink = link;
            }
        }
        if (!activeLink) {
            activeLink = document.createElement("a");
            activeLink.href = url;
            activeLink.textContent = result.conversation_title;
            const item = document.createElement("li");
            item.className = "aster-chat-row";
            item.dataset.renameUrl = result.rename_url;
            item.dataset.deleteUrl = result.delete_url;
            item.append(activeLink);
            addChatOptions(item);
        }
        activeLink.setAttribute("aria-current", "page");
        closeChatActions();
        chatList.prepend(activeLink.parentElement);
        chatNav.hidden = false;
    }

    function* appendWords(source, target) {
        for (const node of source.childNodes) {
            if (node.nodeType === Node.TEXT_NODE) {
                const text = target.appendChild(document.createTextNode(""));
                for (const word of node.data.match(/\S+\s*|\s+/gu) || []) {
                    text.appendData(word);
                    if (word.trim()) {
                        yield;
                    }
                }
            } else {
                const element = target.appendChild(node.cloneNode(false));
                yield* appendWords(node, element);
            }
        }
    }

    async function revealReply(target, html) {
        // The response contains only Markdown already sanitized by Django.
        const source = document.createElement("template");
        source.innerHTML = html;
        const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
        if (motion.matches) {
            target.append(source.content);
            return;
        }

        const wordCount = source.content.textContent.match(/\S+/gu)?.length || 1;
        const millisecondsPerWord = Math.min(28, 6500 / wordCount);
        const words = appendWords(source.content, target);
        let start;
        let shown = 0;

        target.setAttribute("aria-busy", "true");
        await new Promise((resolve) => {
            function frame(now) {
                start ??= now;
                const followReply = scrollArea.scrollHeight - scrollArea.scrollTop - scrollArea.clientHeight < 48;
                const limit = motion.matches ? Infinity : 1 + Math.floor((now - start) / millisecondsPerWord);
                let done = false;
                while (!done && shown < limit) {
                    done = words.next().done;
                    shown++;
                }
                if (followReply) {
                    scrollArea.scrollTop = scrollArea.scrollHeight;
                }
                if (done) {
                    resolve();
                } else {
                    window.requestAnimationFrame(frame);
                }
            }
            window.requestAnimationFrame(frame);
        });
        target.removeAttribute("aria-busy");
    }

    input.addEventListener("keydown", (event) => {
        if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
            event.preventDefault();
            if (!send.disabled) {
                form.requestSubmit();
            }
        }
    });

    form.addEventListener("submit", async (event) => {
        event.preventDefault();
        if (send.disabled) {
            return;
        }

        const draft = input.value.trim();
        if (!draft) {
            error.textContent = "Enter a cybersecurity question.";
            input.focus();
            return;
        }

        const body = new FormData(form);
        body.set("question", draft);
        const turn = pending.content.cloneNode(true);
        const question = turn.querySelector(".aster-question");
        const answer = turn.querySelector(".aster-answer");
        const thinking = turn.querySelector(".aster-thinking");
        const reply = turn.querySelector(".aster-reply");

        error.textContent = "";
        question.textContent = draft;
        input.value = "";
        input.readOnly = true;
        send.disabled = true;
        attach.disabled = true;
        sources.inert = true;
        empty.hidden = true;
        thread.append(turn);
        status.textContent = "Aster is thinking.";
        thinking.scrollIntoView({ block: "nearest" });

        try {
            const response = await fetch(form.action, {
                method: "POST",
                mode: "same-origin",
                headers: { Accept: "application/json" },
                body,
            });
            if (response.redirected) {
                throw new Error("Your session has ended. Refresh the page and sign in to continue.");
            }
            if (!response.headers.get("content-type")?.includes("application/json")) {
                throw new Error("Aster could not load a reply. Please try again.");
            }
            const result = await response.json();
            if (!response.ok || typeof result.reply_html !== "string") {
                throw new Error(result.error || "Aster could not load a reply. Please try again.");
            }
            selectChat(result);
            for (const box of boxes) {
                box.checked = false;
            }
            sources.replaceChildren();
            thinking.remove();
            status.textContent = "";
            await revealReply(reply, result.reply_html);
            if (result.notification_url) {
                document.dispatchEvent(new CustomEvent("badge:earned", { detail: { url: result.notification_url } }));
            }
        } catch (problem) {
            question.remove();
            answer.remove();
            empty.hidden = thread.childElementCount > 0;
            error.textContent = problem instanceof TypeError
                ? "Could not connect to CyberHub. Please try again."
                : problem.message;
            input.value = draft;
        } finally {
            thinking.remove();
            status.textContent = "";
            input.readOnly = false;
            send.disabled = false;
            attach.disabled = false;
            sources.inert = false;
        }
    });
})();
