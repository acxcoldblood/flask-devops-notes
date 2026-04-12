document.addEventListener("DOMContentLoaded", () => {
  const terminal = document.getElementById("labTerminal");
  const commandInput = document.getElementById("labCommandInput");
  const commandForm = document.getElementById("labCommandForm");
  const runButton = document.getElementById("labRunButton");
  const clearButton = document.getElementById("labClearOutput");
  const copyButton = document.getElementById("labCopyOutput");

  if (terminal) {
    terminal.scrollTop = terminal.scrollHeight;
  }

  if (!commandInput || !commandForm) return;

  // Keep terminal workflow smooth after each page reload.
  commandInput.focus();

  const historyKey = "labs_command_history";
  let commandHistory = [];
  let historyIndex = -1;

  try {
    commandHistory = JSON.parse(localStorage.getItem(historyKey) || "[]");
    if (!Array.isArray(commandHistory)) commandHistory = [];
  } catch (e) {
    commandHistory = [];
  }

  commandInput.addEventListener("keydown", (e) => {
    if (e.key === "ArrowUp") {
      e.preventDefault();
      if (!commandHistory.length) return;
      historyIndex = historyIndex < commandHistory.length - 1 ? historyIndex + 1 : historyIndex;
      commandInput.value = commandHistory[commandHistory.length - 1 - historyIndex] || "";
      return;
    }

    if (e.key === "ArrowDown") {
      e.preventDefault();
      if (!commandHistory.length) return;
      historyIndex = historyIndex > 0 ? historyIndex - 1 : -1;
      commandInput.value = historyIndex === -1 ? "" : commandHistory[commandHistory.length - 1 - historyIndex];
      return;
    }
  });

  commandForm.addEventListener("submit", () => {
    const command = commandInput.value.trim();
    if (command) {
      commandHistory.push(command);
      commandHistory = commandHistory.slice(-100);
      localStorage.setItem(historyKey, JSON.stringify(commandHistory));
    }
    historyIndex = -1;

    if (runButton) {
      runButton.disabled = true;
      runButton.textContent = "Running...";
      runButton.classList.add("opacity-80", "cursor-not-allowed");
    }
  });

  if (clearButton && terminal) {
    clearButton.addEventListener("click", () => {
      terminal.innerHTML = '<div class="text-zinc-500">Output cleared in this view. Run another command to continue.</div>';
    });
  }

  if (copyButton && terminal) {
    copyButton.addEventListener("click", async () => {
      const output = terminal.innerText.trim();
      if (!output) return;
      try {
        await navigator.clipboard.writeText(output);
        copyButton.textContent = "Copied";
        setTimeout(() => {
          copyButton.textContent = "Copy Output";
        }, 1200);
      } catch (e) {
        copyButton.textContent = "Copy Failed";
        setTimeout(() => {
          copyButton.textContent = "Copy Output";
        }, 1200);
      }
    });
  }
});
