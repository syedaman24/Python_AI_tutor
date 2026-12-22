(function () {
  "use strict";

  const tabsRoot = document.querySelector("[data-result-tabs]");
  if (tabsRoot) {
    document.documentElement.classList.add("js-enhanced");
    const tabs = Array.from(tabsRoot.querySelectorAll('[role="tab"]'));
    const panels = Array.from(tabsRoot.querySelectorAll('[role="tabpanel"]'));
    const announcement = document.getElementById("tab-announcement");
    let activeIndex = 0;

    function activateTab(index, moveFocus = false) {
      activeIndex = Math.max(0, Math.min(tabs.length - 1, index));
      tabs.forEach((tab, tabIndex) => {
        const active = tabIndex === activeIndex;
        tab.classList.toggle("active", active);
        tab.setAttribute("aria-selected", String(active));
        tab.tabIndex = active ? 0 : -1;
      });
      panels.forEach((panel, panelIndex) => {
        panel.hidden = panelIndex !== activeIndex;
      });
      tabsRoot.style.setProperty("--tab-index", String(activeIndex));
      tabsRoot.style.setProperty("--tab-x", String(activeIndex % 2));
      tabsRoot.style.setProperty("--tab-y", String(Math.floor(activeIndex / 2)));
      if (announcement) announcement.textContent = tabs[activeIndex].querySelector("b").textContent + " panel";
      if (moveFocus) tabs[activeIndex].focus();
    }

    tabs.forEach((tab, index) => {
      tab.addEventListener("click", () => activateTab(index));
      tab.addEventListener("keydown", (event) => {
        let next = null;
        if (event.key === "ArrowRight" || event.key === "ArrowDown") next = (index + 1) % tabs.length;
        if (event.key === "ArrowLeft" || event.key === "ArrowUp") next = (index - 1 + tabs.length) % tabs.length;
        if (event.key === "Home") next = 0;
        if (event.key === "End") next = tabs.length - 1;
        if (next !== null) {
          event.preventDefault();
          activateTab(next, true);
        }
      });
    });

    tabsRoot.querySelectorAll("[data-open-tab]").forEach((link) => {
      link.addEventListener("click", (event) => {
        const target = tabs.find((tab) => tab.id === "tab-" + link.dataset.openTab);
        if (!target) return;
        event.preventDefault();
        activateTab(tabs.indexOf(target), true);
      });
    });

    activateTab(0);

    let startX = 0;
    let startY = 0;
    tabsRoot.addEventListener("touchstart", (event) => {
      if (event.target.closest("button, input, textarea, select, a, label, .trace-code, .trace-svg")) return;
      if (event.touches.length !== 1) return;
      startX = event.touches[0].clientX;
      startY = event.touches[0].clientY;
    }, { passive: true });
    tabsRoot.addEventListener("touchend", (event) => {
      if (!startX && !startY) return;
      if (event.changedTouches.length !== 1) {
        startX = startY = 0;
        return;
      }
      const dx = event.changedTouches[0].clientX - startX;
      const dy = event.changedTouches[0].clientY - startY;
      startX = startY = 0;
      if (Math.abs(dx) < 55 || Math.abs(dx) <= Math.abs(dy) * 1.25) return;
      activateTab(activeIndex + (dx < 0 ? 1 : -1), true);
    }, { passive: true });
  }

  function getCookie(name) {
    const cookie = document.cookie.split("; ").find((item) => item.startsWith(name + "="));
    return cookie ? decodeURIComponent(cookie.split("=").slice(1).join("=")) : "";
  }

  const explanationNode = document.getElementById("explanation-data");
  if (explanationNode) {
    const explanations = JSON.parse(explanationNode.textContent);
    const correctedCode = document.querySelector(".corrected-code");
    const correctedText = correctedCode ? correctedCode.textContent : "";
    const panel = document.getElementById("explanation-parts");
    const tabs = Array.from(document.querySelectorAll(".level-tab"));
    function selectLevel(level) {
      const parts = explanations[level] || [];
      panel.replaceChildren();
      parts.forEach((part, index) => {
        const article = document.createElement("article");
        article.className = "explanation-part";
        const marker = document.createElement("span");
        marker.className = "part-marker part-" + part[0];
        marker.textContent = String(index + 1).padStart(2, "0");
        const body = document.createElement("div");
        const heading = document.createElement("h3");
        heading.textContent = part[1];
        const text = document.createElement("p");
        text.textContent = part[2];
        body.append(heading, text);
        if (part[0] === "correct" && correctedText) {
          const pre = document.createElement("pre");
          pre.className = "corrected-code";
          const code = document.createElement("code");
          code.textContent = correctedText;
          pre.append(code);
          body.append(pre);
        }
        article.append(marker, body);
        panel.append(article);
      });
      tabs.forEach((tab) => {
        const active = tab.dataset.level === level;
        tab.classList.toggle("active", active);
        tab.setAttribute("aria-pressed", String(active));
      });
    }
    tabs.forEach((tab) => tab.addEventListener("click", () => selectLevel(tab.dataset.level)));
  }

  const followup = document.querySelector(".followup-form");
  if (followup) {
    followup.addEventListener("submit", async (event) => {
      event.preventDefault();
      const feedback = document.getElementById("followup-feedback");
      const selected = followup.querySelector('input[name="answer"]:checked');
      if (!selected) {
        feedback.textContent = "Choose an option before checking your answer.";
        feedback.style.color = "#a36e27";
        return;
      }
      const button = followup.querySelector('button[type="submit"]');
      button.disabled = true;
      try {
        const response = await fetch(followup.dataset.url, {
          method: "POST",
          body: new FormData(followup),
          headers: { "X-CSRFToken": getCookie("csrftoken"), "X-Requested-With": "XMLHttpRequest" },
          credentials: "same-origin",
        });
        const data = await response.json();
        feedback.textContent = data.feedback || data.error || "Your answer was recorded.";
        feedback.style.color = data.correct ? "#218c83" : "#a36e27";
      } catch (error) {
        feedback.textContent = "We couldn’t save that answer. Please try again.";
        feedback.style.color = "#a36e27";
      } finally {
        button.disabled = false;
      }
    });
  }

  const practiceForm = document.querySelector(".ai-practice-form");
  if (practiceForm) {
    const answerInput = practiceForm.querySelector('textarea[name="answer"]');
    const feedback = document.getElementById("practice-answer-feedback");
    const hintButton = document.getElementById("practice-hint-button");
    const hintPanel = document.getElementById("practice-hint");
    const hintList = document.getElementById("practice-hint-list");
    const checkButton = practiceForm.querySelector('button[type="submit"]');
    let nextHint = 1;

    practiceForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (!answerInput.value.trim()) {
        feedback.textContent = "Write your Python solution before checking it.";
        return;
      }

      checkButton.disabled = true;
      feedback.className = "practice-answer-feedback";
      feedback.textContent = "Running your solution against the practice tests…";
      try {
        const response = await fetch(practiceForm.dataset.url, {
          method: "POST",
          body: new FormData(practiceForm),
          headers: {
            "X-CSRFToken": getCookie("csrftoken"),
            "X-Requested-With": "XMLHttpRequest",
          },
          credentials: "same-origin",
        });
        const data = await response.json();
        if (!response.ok || !data.checked) {
          feedback.textContent = data.error || data.message || "We couldn’t check that answer. Please retry.";
          return;
        }
        feedback.className = "practice-answer-feedback status-" + data.status;
        feedback.textContent = data.feedback || "Your answer was checked.";
      } catch (error) {
        feedback.textContent = "We couldn’t check that answer. Please try again.";
      } finally {
        checkButton.disabled = false;
      }
    });

    answerInput.addEventListener("input", () => {
      feedback.textContent = "";
      feedback.className = "practice-answer-feedback";
    });

    hintButton.addEventListener("click", async () => {
      hintButton.disabled = true;
      const formData = new FormData(practiceForm);
      formData.set("level", String(nextHint));
      try {
        const response = await fetch(practiceForm.dataset.hintUrl, {
          method: "POST",
          body: formData,
          headers: {
            "X-CSRFToken": getCookie("csrftoken"),
            "X-Requested-With": "XMLHttpRequest",
          },
          credentials: "same-origin",
        });
        const data = await response.json();
        if (!response.ok || !data.hint) {
          feedback.textContent = data.error || "We couldn’t load the hint. Please try again.";
          return;
        }

        const item = document.createElement("li");
        const label = document.createElement("strong");
        const text = document.createElement("p");
        label.textContent = "Hint " + nextHint;
        text.textContent = data.hint;
        item.append(label, text);
        hintList.append(item);
        hintPanel.hidden = false;
        nextHint += 1;
        if (nextHint > 3) {
          hintButton.hidden = true;
        } else {
          hintButton.textContent = "Reveal hint " + nextHint + " of 3";
        }
      } catch (error) {
        feedback.textContent = "We couldn’t load the hint. Please try again.";
      } finally {
        if (nextHint <= 3) {
          hintButton.disabled = false;
        }
      }
    });
  }

  const ratingForm = document.querySelector(".rating-form");
  if (ratingForm) {
    ratingForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const status = document.getElementById("rating-status");
      if (!ratingForm.querySelector('input[name="rating"]:checked')) {
        status.textContent = "Choose a rating from 1 to 5.";
        status.style.color = "#a36e27";
        return;
      }
      try {
        const response = await fetch(ratingForm.dataset.url, {
          method: "POST",
          body: new FormData(ratingForm),
          headers: { "X-CSRFToken": getCookie("csrftoken"), "X-Requested-With": "XMLHttpRequest" },
          credentials: "same-origin",
        });
        const data = await response.json();
        status.textContent = data.saved ? "Thanks — your rating has been saved." : (data.error || "Could not save your rating.");
      } catch (error) {
        status.textContent = "Could not save your rating. Please try again.";
      }
    });
  }
})();
