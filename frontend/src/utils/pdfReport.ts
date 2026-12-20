import { jsPDF } from "jspdf";
import type {
  CampaignRecord,
  CampaignReport,
  CapacityProfile,
  ExecutionSummary,
} from "../types/kakarot";

function slugify(value: string): string {
  return (
    value
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-|-$/g, "") || "campaign"
  );
}

export function downloadCampaignReportPdf(
  campaign: CampaignRecord,
  report: CampaignReport,
  execution: ExecutionSummary | null
): void {
  const doc = new jsPDF({ unit: "pt", format: "a4" });
  const pageWidth = doc.internal.pageSize.getWidth();
  const pageHeight = doc.internal.pageSize.getHeight();
  const margin = 44;
  const maxWidth = pageWidth - margin * 2;
  let y = 48;

  const ensureSpace = (needed = 40) => {
    if (y + needed > pageHeight - 44) {
      doc.addPage();
      y = 48;
    }
  };

  const addHeading = (text: string) => {
    ensureSpace(32);
    doc.setFont("helvetica", "bold");
    doc.setFontSize(12);
    doc.setTextColor(25, 28, 34);
    doc.text(text, margin, y);
    y += 16;
  };

  const addParagraph = (text: string, size = 10, color: [number, number, number] = [55, 60, 70]) => {
    doc.setFont("helvetica", "normal");
    doc.setFontSize(size);
    doc.setTextColor(...color);
    const lines = doc.splitTextToSize(text, maxWidth) as string[];
    for (const line of lines) {
      ensureSpace(16);
      doc.text(line, margin, y);
      y += 14;
    }
    y += 4;
  };

  const addBullets = (title: string, items: string[], emptyLabel: string) => {
    addHeading(title);
    if (!items.length) {
      addParagraph(emptyLabel, 10, [110, 115, 125]);
      return;
    }
    for (const item of items) {
      addParagraph(`• ${item}`);
    }
  };

  // Header Banner
  doc.setFillColor(20, 22, 26);
  doc.rect(0, 0, pageWidth, 88, "F");
  doc.setFont("helvetica", "bold");
  doc.setFontSize(18);
  doc.setTextColor(244, 239, 230);
  doc.text("KAKAROT — Testing & Capacity Report", margin, 38);

  doc.setFont("helvetica", "normal");
  doc.setFontSize(10);
  doc.setTextColor(190, 185, 175);
  doc.text(
    `Campaign: ${report.campaign_name}  |  Target: ${campaign.target.target_url}`,
    margin,
    58
  );
  doc.text(
    `Verdict: ${report.overall_verdict.toUpperCase()}  |  Generated: ${new Date(report.generated_at).toLocaleString()}`,
    margin,
    74
  );

  y = 112;

  addHeading("Executive Summary");
  addParagraph(report.executive_summary);

  const snapshot = report.metrics_snapshot as Record<string, unknown>;
  const capacity =
    (execution?.capacity_profile ??
      (snapshot?.capacity_profile as CapacityProfile | undefined)) ||
    null;

  if (capacity) {
    addHeading("Concurrent User Capacity");
    addParagraph(
      `Safe Limit: ${capacity.recommended_max_concurrent_users} concurrent users  |  Max Tested: ${capacity.max_tested_users} users` +
        (capacity.breaking_point_users
          ? `  |  Degraded at: ${capacity.breaking_point_users} users`
          : "  |  No breaking point reached")
    );
    if (capacity.capacity_verdict) {
      addParagraph(capacity.capacity_verdict);
    }
    for (const stage of capacity.stages) {
      addParagraph(
        `  - ${stage.virtual_users} concurrent user(s): ${stage.total_requests} req, ` +
          `${stage.requests_per_second} RPS, avg ${stage.avg_latency_ms}ms, p95 ${stage.p95_latency_ms}ms, ` +
          `errors ${(stage.error_rate * 100).toFixed(1)}% [${stage.passed ? "PASS" : "SLOW/FAIL"}]`,
        9
      );
    }
  }

  const totalReq = Number(snapshot?.total_requests ?? execution?.total_requests ?? 0);
  const okReq = Number(snapshot?.successful_requests ?? execution?.successful_requests ?? 0);
  const successRate = totalReq > 0 ? ((okReq / totalReq) * 100).toFixed(1) : "0.0";
  addHeading("Key Performance Metrics");
  addParagraph(
    `Total Actions: ${totalReq}  |  Success Rate: ${successRate}%  |  ` +
      `Throughput: ${snapshot?.requests_per_second ?? execution?.requests_per_second ?? 0} RPS`
  );
  addParagraph(
    `Latency — Typical (p50): ${snapshot?.p50_latency_ms ?? execution?.p50_latency_ms ?? 0}ms  |  ` +
      `p95: ${snapshot?.p95_latency_ms ?? execution?.p95_latency_ms ?? 0}ms  |  ` +
      `p99: ${snapshot?.p99_latency_ms ?? execution?.p99_latency_ms ?? 0}ms`
  );

  addBullets("Key Findings", report.key_findings, "No notable findings.");
  addBullets("Bottlenecks", report.bottlenecks, "No bottlenecks detected.");
  addBullets("Root Causes", report.root_causes, "No root causes reported.");
  addBullets("Recommended Next Steps", report.recommendations, "No extra actions needed.");

  addHeading(
    `Validation Checks (${report.validation_summary.passed_checks}/${report.validation_summary.total_checks} passed)`
  );
  for (const check of report.validation_summary.checks) {
    addParagraph(
      `[${check.passed ? "PASS" : "FAIL"}] ${check.check_name} (${check.severity}) — ${check.details}`,
      9
    );
  }

  doc.save(`kakarot-report-${slugify(report.campaign_name)}.pdf`);
}
