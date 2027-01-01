import type { Dashboard } from "./api";

export function exportSummary(data: Dashboard) {
  const link = document.createElement("a");
  const file = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(file);
  link.href = url;
  link.download = "disha-evaluations-" + data.checked.slice(0, 10) + ".json";
  document.body.appendChild(link);
  try {
    link.click();
  } finally {
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
}
