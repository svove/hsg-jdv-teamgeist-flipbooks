const embedHtml = document.querySelector("#embed-html");
const copyButton = document.querySelector("#copy-html");
const copyStatus = document.querySelector("#copy-status");

if (embedHtml && copyButton && copyStatus) {
  copyButton.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(embedHtml.value);
      copyStatus.textContent = "HTML copied to clipboard.";
    } catch {
      embedHtml.focus();
      embedHtml.select();
      const copied = document.execCommand("copy");
      copyStatus.textContent = copied
        ? "HTML copied to clipboard."
        : "Copy was blocked. Select and copy the HTML above.";
    }
  });
}
