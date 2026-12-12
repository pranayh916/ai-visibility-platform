"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { DashboardShell } from "@/components/DashboardShell";
import { useAuth } from "@/lib/AuthContext";
import { apiClient } from "@/lib/api";
import type {
  Business,
  TestLabCompareResponse,
  TestLabConfigItem,
  TestLabRunItem,
} from "@/types/api";

export default function TestLabPage() {
  const { activeTenant } = useAuth();
  const [businesses, setBusinesses] = useState<Business[]>([]);
  const [selectedBizId, setSelectedBizId] = useState("");
  const [configs, setConfigs] = useState<TestLabConfigItem[]>([]);
  const [runs, setRuns] = useState<TestLabRunItem[]>([]);
  const [name, setName] = useState("");
  const [questions, setQuestions] = useState<Array<{id: string; question_text: string; expected_fact_keys: string[]}>>([]);
  const [questionMessage, setQuestionMessage] = useState<string | null>(null);
  const [provider, setProvider] = useState<"mock" | "gemini" | "openai" | "perplexity">("mock");
  const [executionMode, setExecutionMode] = useState<"mock" | "live">("mock");
  const [compareA, setCompareA] = useState("");
  const [compareB, setCompareB] = useState("");
  const [comparison, setComparison] = useState<TestLabCompareResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const canRun = activeTenant ? activeTenant.role !== "viewer" : false;

  const loadBusinesses = useCallback(async () => {
    if (!activeTenant) return;
    setLoading(true);
    setError(null);
    try {
      const rows = await apiClient.listBusinesses(activeTenant.id);
      setBusinesses(rows);
      if (rows.length > 0 && !selectedBizId) {
        setSelectedBizId(rows[0].id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load businesses.");
    } finally {
      setLoading(false);
    }
  }, [activeTenant, selectedBizId]);

  const loadLabData = useCallback(async () => {
    if (!activeTenant || !selectedBizId) return;
    setError(null);
    try {
      const [cfgRows, runRows] = await Promise.all([
        apiClient.listTestLabConfigs(activeTenant.id, selectedBizId),
        apiClient.listTestLabRuns(activeTenant.id, selectedBizId),
      ]);
      setConfigs(cfgRows);
      setRuns(runRows);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Test Lab data.");
    }
  }, [activeTenant, selectedBizId]);

  useEffect(() => {
    loadBusinesses();
  }, [loadBusinesses]);

  useEffect(() => {
    loadLabData();
  }, [loadLabData]);

  const handleCreateConfig = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeTenant || !selectedBizId || !canRun) return;
    if (name.trim().length < 2 || questions.length === 0) {
      setError(questions.length === 0 ? "Generate questions from verified facts before saving a suite." : "Test configuration name must be at least 2 characters.");
      return;
    }
    setError(null);
    try {
      await apiClient.createTestLabConfig(activeTenant.id, selectedBizId, {
        name: name.trim(),
        fact_categories: [],
        questions,
        provider,
        execution_mode: executionMode,
      });
      setName("");
      setQuestions([]);
      setQuestionMessage(null);
      await loadLabData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create test config.");
    }
  };

  const handleGenerateQuestions = async () => {
    if (!activeTenant || !selectedBizId) return;
    setError(null);
    try {
      const result = await apiClient.generateTestLabQuestions(activeTenant.id, selectedBizId);
      setQuestions(result.questions.map(({ id, question_text, expected_fact_keys }) => ({ id, question_text, expected_fact_keys })));
      setQuestionMessage(result.message);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate questions.");
    }
  };

  const handleRunConfig = async (configId: string) => {
    if (!activeTenant || !canRun) return;
    setError(null);
    try {
      await apiClient.startTestLabRun(activeTenant.id, configId, false);
      await loadLabData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to run test.");
    }
  };

  const handleCompare = async () => {
    if (!activeTenant || !compareA || !compareB) return;
    setError(null);
    try {
      setComparison(await apiClient.compareTestLabRuns(activeTenant.id, compareA, compareB));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to compare runs.");
    }
  };

  return (
    <DashboardShell>
      <div className="space-y-6">
        <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold text-slate-900">Agent Test Lab</h1>
            <p className="text-sm text-slate-600 mt-1">
              Evaluate how accurately AI agents retrieve and state verified Fact Vault records.
            </p>
          </div>
          <select
            aria-label="Select business"
            value={selectedBizId}
            onChange={(e) => setSelectedBizId(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
          >
            {businesses.map((b) => (
              <option key={b.id} value={b.id}>
                {b.name}
              </option>
            ))}
          </select>
        </div>

        {error && (
          <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
            {error}
          </div>
        )}

        {canRun && selectedBizId && (
          <form
            onSubmit={handleCreateConfig}
            className="bg-white border border-slate-200 rounded-xl p-5 space-y-4"
          >
            <h2 className="text-base font-semibold text-slate-900">Create Test Suite</h2>
            <button type="button" onClick={handleGenerateQuestions} className="rounded-lg border border-indigo-300 px-3 py-2 text-sm text-indigo-700">
              Generate from Verified Facts
            </button>
            {questionMessage && <p role="status" className="text-sm text-slate-600">{questionMessage}</p>}
            {questions.map((question) => (
              <div key={question.id} className="rounded-lg bg-slate-50 p-3 text-sm">
                <p>{question.question_text}</p>
                <p className="mt-1 text-xs text-slate-500">Expected verified keys: {question.expected_fact_keys.join(", ")}</p>
              </div>
            ))}
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">Suite Name</label>
                <input
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="e.g. Contact & Hours Accuracy"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  required
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">Provider</label>
                <select
                  value={provider}
                  onChange={(e) =>
                    setProvider(e.target.value as "mock" | "gemini" | "openai" | "perplexity")
                  }
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                >
                  <option value="mock">Mock Grounding Agent</option>
                  <option value="gemini">Gemini</option>
                  <option value="openai">OpenAI</option>
                  <option value="perplexity">Perplexity</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">Mode</label>
                <select
                  value={executionMode}
                  onChange={(e) => setExecutionMode(e.target.value as "mock" | "live")}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                >
                  <option value="mock">Mock</option>
                  <option value="live">Live Provider</option>
                </select>
              </div>
            </div>
            <button
              type="submit"
              disabled={questions.length === 0}
              className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
            >
              Save {questions.length} Question{questions.length === 1 ? "" : "s"} as Suite
            </button>
          </form>
        )}

        <div className="bg-white border border-slate-200 rounded-xl p-5">
          <h2 className="text-base font-semibold text-slate-900 mb-3">Saved Test Suites</h2>
          {loading ? (
            <div className="text-sm text-slate-500">Loading test suites...</div>
          ) : configs.length === 0 ? (
            <div className="text-sm text-slate-500">No test suites configured for this business.</div>
          ) : (
            <div className="space-y-3">
              {configs.map((c) => (
                <div
                  key={c.id}
                  className="flex flex-col md:flex-row md:items-center md:justify-between border border-slate-200 rounded-lg p-3 gap-2"
                >
                  <div>
                    <div className="font-medium text-slate-900">{c.name}</div>
                    <div className="text-xs text-slate-500">
                      Provider: {c.provider} ({c.execution_mode}) • {c.questions.length} question(s)
                    </div>
                  </div>
                  {canRun && (
                    <button
                      onClick={() => handleRunConfig(c.id)}
                      className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-700"
                    >
                      Run Test
                    </button>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-4">
          <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-3">
            <h2 className="text-base font-semibold text-slate-900">Test Run History</h2>
            {runs.length >= 2 && (
              <div className="flex flex-wrap items-center gap-2">
                <select
                  value={compareA}
                  onChange={(e) => setCompareA(e.target.value)}
                  className="rounded border border-slate-300 px-2 py-1 text-xs"
                >
                  <option value="">Baseline run...</option>
                  {runs.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.provider} ({new Date(r.created_at).toLocaleTimeString()})
                    </option>
                  ))}
                </select>
                <select
                  value={compareB}
                  onChange={(e) => setCompareB(e.target.value)}
                  className="rounded border border-slate-300 px-2 py-1 text-xs"
                >
                  <option value="">Target run...</option>
                  {runs.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.provider} ({new Date(r.created_at).toLocaleTimeString()})
                    </option>
                  ))}
                </select>
                <button
                  onClick={handleCompare}
                  className="rounded bg-slate-800 px-3 py-1 text-xs text-white"
                >
                  Compare Runs
                </button>
              </div>
            )}
          </div>

          {comparison && (
            <div className="rounded-lg border border-indigo-200 bg-indigo-50 p-3 text-xs text-indigo-900">
              Accuracy Delta: <strong>{comparison.accuracy_delta ?? "N/A"}</strong> | Coverage Delta:{" "}
              <strong>{comparison.coverage_delta ?? "N/A"}</strong>
              <span> | Regression detected: <strong>{comparison.regression_detected ? "Yes" : "No"}</strong></span>
            </div>
          )}

          {runs.length === 0 ? (
            <div className="text-sm text-slate-500">No Test Lab runs executed yet.</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="min-w-full text-sm">
                <thead>
                  <tr className="border-b border-slate-200 text-left text-xs text-slate-500">
                    <th className="py-2 pr-4">Status</th>
                    <th className="py-2 pr-4">Provider</th>
                    <th className="py-2 pr-4">Accuracy</th>
                    <th className="py-2 pr-4">Coverage</th>
                    <th className="py-2 pr-4">Questions</th>
                    <th className="py-2">Detail</th>
                  </tr>
                </thead>
                <tbody>
                  {runs.map((r) => (
                    <tr key={r.id} className="border-b border-slate-100">
                      <td className="py-2 pr-4 font-medium">{r.status}</td>
                      <td className="py-2 pr-4">
                        {r.provider} ({r.execution_mode})
                      </td>
                      <td className="py-2 pr-4">
                        {r.overall_accuracy_score !== null
                          ? `${Math.round(r.overall_accuracy_score * 100)}%`
                          : "N/A"}
                      </td>
                      <td className="py-2 pr-4">
                        {r.fact_coverage_score !== null
                          ? `${Math.round(r.fact_coverage_score * 100)}%`
                          : "N/A"}
                      </td>
                      <td className="py-2 pr-4">
                        {r.completed_questions}/{r.total_questions} (failed: {r.failed_questions})
                      </td>
                      <td className="py-2">
                        <Link
                          href={`/test-lab/runs/${r.id}`}
                          className="text-xs font-medium text-indigo-600 hover:underline"
                        >
                          View Results
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </DashboardShell>
  );
}
