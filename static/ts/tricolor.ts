interface CounterMetric {
  id: string;
  target: number;
  suffix?: string;
}

function animateLightCount(el: HTMLElement, target: number, suffix: string = "", durationMs: number = 950): void {
  const reducedMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (reducedMotion || target <= 0) {
    el.textContent = `${target}${suffix}`;
    return;
  }
  const start = performance.now();
  const step = (now: number): void => {
    const progress = Math.min(1, (now - start) / durationMs);
    const eased = 1 - Math.pow(1 - progress, 3);
    const current = Math.round(target * eased);
    el.textContent = `${current}${suffix}`;
    if (progress < 1) {
      requestAnimationFrame(step);
    }
  };
  requestAnimationFrame(step);
}

async function hydrateTricolorCounters(): Promise<void> {
  const defaults: CounterMetric[] = [
    { id: "cnt-schemes", target: 12, suffix: "" },
    { id: "cnt-accuracy", target: 100, suffix: "%" },
    { id: "cnt-alerts", target: 4, suffix: "+" },
  ];

  try {
    const [schRes, alRes] = await Promise.all([
      fetch("/api/scholarships").catch(() => null),
      fetch("/api/alerts").catch(() => null),
    ]);
    if (schRes && schRes.ok) {
      const schData = (await schRes.json()) as { scholarships?: unknown[] };
      if (Array.isArray(schData.scholarships) && schData.scholarships.length > 0) {
        defaults[0].target = schData.scholarships.length;
      }
    }
    if (alRes && alRes.ok) {
      const alData = (await alRes.json()) as { alerts?: unknown[] };
      if (Array.isArray(alData.alerts)) {
        defaults[2].target = Math.max(4, alData.alerts.length);
      }
    }
  } catch {
  }

  defaults.forEach((metric) => {
    const el = document.getElementById(metric.id);
    if (el) {
      animateLightCount(el, metric.target, metric.suffix || "");
    }
  });
}

document.addEventListener("DOMContentLoaded", () => {
  void hydrateTricolorCounters();
});
