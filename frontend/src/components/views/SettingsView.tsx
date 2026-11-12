import React, { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  Settings,
  Server,
  Cpu,
  Database,
  Gauge,
  RefreshCw,
} from 'lucide-react';
import { HealthResponse, OpsSummaryResponse } from '../../types/api';
import { apiService } from '../../services/api';

interface SettingsViewProps {
  health: HealthResponse | null;
  onRefreshHealth: () => void;
}

export const SettingsView: React.FC<SettingsViewProps> = ({ health, onRefreshHealth }) => {
  const [probeResult, setProbeResult] = useState<string | null>(null);
  const [probeLoading, setProbeLoading] = useState(false);
  const [ops, setOps] = useState<OpsSummaryResponse | null>(null);
  const [opsError, setOpsError] = useState<string | null>(null);

  const providerId =
    ops?.provider.primary_provider ??
    health?.provider?.primary_provider ??
    'groq';
  const isStandIn = providerId === 'stand-in' || providerId === 'standin';
  const providerLabel = isStandIn ? 'Stand-in provider' : 'Groq API';
  const activeModel = isStandIn
    ? ops?.provider.standin_model ??
      health?.provider?.standin_model ??
      'stand-in-relay-v1'
    : health?.model ?? 'openai/gpt-oss-20b';
  const appVersion = health?.app_version ?? '1.2.0';
  const gatewayPath = `${window.location.origin}/api`;

  const loadOps = useCallback(async () => {
    setOpsError(null);
    try {
      setOps(await apiService.getOpsSummary());
    } catch (err: unknown) {
      setOpsError(err instanceof Error ? err.message : 'Operational metrics unavailable.');
    }
  }, []);

  useEffect(() => {
    void loadOps();
  }, [loadOps]);

  const runDiagnostics = async () => {
    setProbeLoading(true);
    setProbeResult(null);
    onRefreshHealth();
    try {
      const [h, root, summary] = await Promise.all([
        apiService.getHealth(),
        apiService.getHome(),
        apiService.getOpsSummary().catch(() => null),
      ]);

      if (summary) {
        setOps(summary);
        setOpsError(null);
      }

      setProbeResult(
        JSON.stringify(
          {
            root_endpoint: root,
            health_endpoint: h,
            ops_summary: summary,
            timestamp: new Date().toISOString(),
          },
          null,
          2
        )
      );
    } catch (err: unknown) {
      setProbeResult(
        JSON.stringify(
          {
            error: err instanceof Error ? err.message : String(err),
            timestamp: new Date().toISOString(),
          },
          null,
          2
        )
      );
    } finally {
      setProbeLoading(false);
    }
  };

  return (
    <div className="flex-1 overflow-y-auto p-6 space-y-6">
      {/* Title */}
      <div className="flex items-center justify-between pb-4 border-b border-obsidian-800">
        <div>
          <h2 className="text-xl font-bold font-serif text-vellum-50 tracking-wide flex items-center space-x-2">
            <Settings className="w-5 h-5 text-gold-400" />
            <span>SYSTEM & PIPELINE CONFIGURATION</span>
          </h2>
          <p className="text-xs text-vellum-400 mt-1">
            Technical architecture parameters for The Relay research assistant.
          </p>
        </div>

        <button
          onClick={runDiagnostics}
          disabled={probeLoading}
          className="px-3.5 py-1.5 rounded-lg bg-obsidian-850 hover:bg-obsidian-800 border border-gold-500/30 text-gold-300 text-xs font-mono flex items-center space-x-1.5 transition-colors"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${probeLoading ? 'animate-spin' : ''}`} />
          <span>Run API Probe</span>
        </button>
      </div>

      {/* Grid of specs */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {/* Backend & Proxy */}
        <div className="academic-card rounded-xl p-5 space-y-3">
          <div className="flex items-center space-x-2 text-gold-400 text-xs font-semibold font-mono uppercase">
            <Server className="w-4 h-4" />
            <span>API Server & Gateway</span>
          </div>
          <div className="space-y-2 text-xs">
            <div className="flex justify-between py-1 border-b border-obsidian-800">
              <span className="text-vellum-400">API Gateway:</span>
              <span className="font-mono text-vellum-200 break-all text-right">
                {gatewayPath}
              </span>
            </div>
            <div className="flex justify-between py-1 border-b border-obsidian-800">
              <span className="text-vellum-400">Vite Reverse Proxy:</span>
              <span className="font-mono text-emerald-400">
                /api &rarr; VITE_API_TARGET
              </span>
            </div>
            <div className="flex justify-between py-1 border-b border-obsidian-800">
              <span className="text-vellum-400">FastAPI Version:</span>
              <span className="font-mono text-vellum-200">{appVersion}</span>
            </div>
            <div className="flex justify-between py-1">
              <span className="text-vellum-400">Connection Status:</span>
              <span
                className={`font-mono ${
                  health?.status === 'healthy' ? 'text-emerald-400' : 'text-red-300'
                }`}
              >
                {health?.status || 'Unreachable'}
              </span>
            </div>
          </div>
        </div>

        {/* Model Backbone */}
        <div className="academic-card rounded-xl p-5 space-y-3">
          <div className="flex items-center space-x-2 text-gold-400 text-xs font-semibold font-mono uppercase">
            <Cpu className="w-4 h-4" />
            <span>LLM Synthesis Engine</span>
          </div>
          <div className="space-y-2 text-xs">
            <div className="flex justify-between py-1 border-b border-obsidian-800">
              <span className="text-vellum-400">Model Name:</span>
              <span className="font-mono text-gold-300 break-all text-right">
                {activeModel}
              </span>
            </div>
            <div className="flex justify-between py-1 border-b border-obsidian-800">
              <span className="text-vellum-400">Provider:</span>
              <span className="font-mono text-vellum-200">{providerLabel}</span>
            </div>
            <div className="flex justify-between py-1 border-b border-obsidian-800">
              <span className="text-vellum-400">Max Completion Tokens:</span>
              <span className="font-mono text-vellum-200">2048</span>
            </div>
            <div className="flex justify-between py-1">
              <span className="text-vellum-400">Grounding Mode:</span>
              <span className="font-mono text-emerald-400">Strict Prompting + ID Validation</span>
            </div>
          </div>
        </div>

        {/* Runtime Protection */}
        <div className="academic-card rounded-xl p-5 space-y-3">
          <div className="flex items-center space-x-2 text-gold-400 text-xs font-semibold font-mono uppercase">
            <Gauge className="w-4 h-4" />
            <span>Runtime Protection</span>
          </div>
          <div className="space-y-2 text-xs">
            <div className="flex justify-between py-1 border-b border-obsidian-800">
              <span className="text-vellum-400">Active / Waiting:</span>
              <span className="font-mono text-vellum-200">
                {ops?.concurrency.requests.active ?? health?.concurrency?.active ?? '—'} /{' '}
                {ops?.concurrency.requests.waiting ?? health?.concurrency?.waiting ?? '—'}
              </span>
            </div>
            <div className="flex justify-between py-1 border-b border-obsidian-800">
              <span className="text-vellum-400">Request Limit:</span>
              <span className="font-mono text-vellum-200">
                {ops?.concurrency.requests.max_concurrent ??
                  health?.concurrency?.max_concurrent ??
                  '—'}{' '}
                workers +{' '}
                {ops?.concurrency.requests.max_queue ??
                  health?.concurrency?.max_queue ??
                  '—'}{' '}
                queued
              </span>
            </div>
            <div className="flex justify-between py-1 border-b border-obsidian-800">
              <span className="text-vellum-400">Upload Slots:</span>
              <span className="font-mono text-vellum-200">
                {ops?.concurrency.uploads.active ?? '—'} active /{' '}
                {ops?.concurrency.uploads.waiting ?? '—'} queued
              </span>
            </div>
            <div className="flex justify-between py-1 border-b border-obsidian-800">
              <span className="text-vellum-400">Primary Provider:</span>
              <span className="font-mono text-vellum-200">
                {ops?.provider.primary_provider ??
                  health?.provider?.primary_provider ??
                  'groq'}
              </span>
            </div>
            <div className="flex justify-between py-1 border-b border-obsidian-800">
              <span className="text-vellum-400">Stand-in Mode:</span>
              <span className="font-mono text-vellum-200">
                {isStandIn
                  ? ops?.provider.standin_mode ??
                    health?.provider?.standin_mode ??
                    '—'
                  : 'not active'}
              </span>
            </div>
            <div className="flex justify-between py-1 border-b border-obsidian-800">
              <span className="text-vellum-400">Circuit Breaker:</span>
              <span
                className={`font-mono ${
                  (ops?.provider.circuit_breaker.state ??
                    health?.provider?.circuit_breaker.state) === 'open'
                    ? 'text-red-300'
                    : 'text-emerald-300'
                }`}
              >
                {ops?.provider.circuit_breaker.state ??
                  health?.provider?.circuit_breaker.state ??
                  '—'}
              </span>
            </div>
            <div className="flex justify-between py-1">
              <span className="text-vellum-400">Stand-in Fallback:</span>
              <span className="font-mono text-vellum-200">
                {ops?.provider.allow_standin_fallback ??
                health?.provider?.allow_standin_fallback
                  ? 'Armed'
                  : 'Disabled'}
              </span>
            </div>
          </div>
        </div>

        {/* Request Metrics */}
        <div className="academic-card rounded-xl p-5 space-y-3">
          <div className="flex items-center space-x-2 text-gold-400 text-xs font-semibold font-mono uppercase">
            <Activity className="w-4 h-4" />
            <span>Request Metrics</span>
          </div>
          {opsError ? (
            <p className="text-xs text-red-300">{opsError}</p>
          ) : (
            <div className="space-y-2 text-xs">
              <div className="flex justify-between py-1 border-b border-obsidian-800">
                <span className="text-vellum-400">Requests Recorded:</span>
                <span className="font-mono text-vellum-200">
                  {ops?.metrics.total_requests ?? '—'}
                </span>
              </div>
              <div className="flex justify-between py-1 border-b border-obsidian-800">
                <span className="text-vellum-400">Fallbacks / Retries:</span>
                <span className="font-mono text-vellum-200">
                  {ops?.metrics.fallback_count ?? '—'} / {ops?.metrics.retry_total ?? '—'}
                </span>
              </div>
              <div className="flex justify-between py-1 border-b border-obsidian-800">
                <span className="text-vellum-400">Outcomes:</span>
                <span className="font-mono text-vellum-200 text-right">
                  {ops?.metrics.outcomes &&
                  Object.keys(ops.metrics.outcomes).length > 0
                    ? Object.entries(ops.metrics.outcomes)
                        .map(([key, count]) => `${key}: ${count}`)
                        .join(' · ')
                    : '—'}
                </span>
              </div>
              <div className="flex justify-between py-1 border-b border-obsidian-800">
                <span className="text-vellum-400">TTFT p95:</span>
                <span className="font-mono text-vellum-200">
                  {ops?.metrics.ttft_ms.p95 !== null && ops?.metrics.ttft_ms.p95 !== undefined
                    ? `${Math.round(ops.metrics.ttft_ms.p95)} ms`
                    : '—'}
                </span>
              </div>
              <div className="flex justify-between py-1 border-b border-obsidian-800">
                <span className="text-vellum-400">Total Latency p95:</span>
                <span className="font-mono text-vellum-200">
                  {ops?.metrics.total_ms.p95 !== null &&
                  ops?.metrics.total_ms.p95 !== undefined
                    ? `${Math.round(ops.metrics.total_ms.p95)} ms`
                    : '—'}
                </span>
              </div>
              <div className="flex justify-between py-1">
                <span className="text-vellum-400">Queue Wait p95:</span>
                <span className="font-mono text-vellum-200">
                  {ops?.metrics.queue_wait_ms.p95 !== null &&
                  ops?.metrics.queue_wait_ms.p95 !== undefined
                    ? `${Math.round(ops.metrics.queue_wait_ms.p95)} ms`
                    : '—'}
                </span>
              </div>
            </div>
          )}
        </div>

        {/* BM25 Index Parameters */}
        <div className="academic-card rounded-xl p-5 space-y-3">
          <div className="flex items-center space-x-2 text-gold-400 text-xs font-semibold font-mono uppercase">
            <Database className="w-4 h-4" />
            <span>BM25 Retrieval Hyperparameters</span>
          </div>
          <div className="space-y-2 text-xs">
            <div className="flex justify-between py-1 border-b border-obsidian-800">
              <span className="text-vellum-400">Term Saturation (k1):</span>
              <span className="font-mono text-vellum-200">1.50</span>
            </div>
            <div className="flex justify-between py-1 border-b border-obsidian-800">
              <span className="text-vellum-400">Length Normalization (b):</span>
              <span className="font-mono text-vellum-200">0.75</span>
            </div>
            <div className="flex justify-between py-1 border-b border-obsidian-800">
              <span className="text-vellum-400">Title Match Boost:</span>
              <span className="font-mono text-gold-300">+3.50 weight</span>
            </div>
            <div className="flex justify-between py-1 border-b border-obsidian-800">
              <span className="text-vellum-400">Exact Title Match Boost:</span>
              <span className="font-mono text-gold-300">+2.00 weight</span>
            </div>
            <div className="flex justify-between py-1 border-b border-obsidian-800">
              <span className="text-vellum-400">Min Query Coverage:</span>
              <span className="font-mono text-vellum-200">40%</span>
            </div>
            <div className="flex justify-between py-1 border-b border-obsidian-800">
              <span className="text-vellum-400">Per-Paper Result Cap:</span>
              <span className="font-mono text-vellum-200">5</span>
            </div>
            <div className="flex justify-between py-1">
              <span className="text-vellum-400">Duplicate Suppression:</span>
              <span className="font-mono text-vellum-200">Jaccard ≥ 0.85</span>
            </div>
          </div>
        </div>

        {/* Chunking Parameters */}
        <div className="academic-card rounded-xl p-5 space-y-3">
          <div className="flex items-center space-x-2 text-gold-400 text-xs font-semibold font-mono uppercase">
            <Database className="w-4 h-4" />
            <span>Chunk Segmentation Specs</span>
          </div>
          <div className="space-y-2 text-xs">
            <div className="flex justify-between py-1 border-b border-obsidian-800">
              <span className="text-vellum-400">Total Chunks Loaded:</span>
              <span className="font-mono text-gold-300">{health?.total_chunks ?? '—'}</span>
            </div>
            <div className="flex justify-between py-1 border-b border-obsidian-800">
              <span className="text-vellum-400">Chunk Size Budget:</span>
              <span className="font-mono text-vellum-200">400 approx. tokens</span>
            </div>
            <div className="flex justify-between py-1 border-b border-obsidian-800">
              <span className="text-vellum-400">Adjacent Overlap:</span>
              <span className="font-mono text-vellum-200">60 approx. tokens</span>
            </div>
            <div className="flex justify-between py-1">
              <span className="text-vellum-400">Cross-Page Policy:</span>
              <span className="font-mono text-vellum-200">Strictly Isolated</span>
            </div>
          </div>
        </div>
      </div>

      {/* Diagnostics output */}
      {probeResult && (
        <div className="space-y-2">
          <div className="text-xs font-mono text-gold-400">Live API Probe Output:</div>
          <pre className="p-4 rounded-xl bg-obsidian-950 border border-obsidian-800 text-xs font-mono text-vellum-200 overflow-x-auto shadow-inner">
            {probeResult}
          </pre>
        </div>
      )}
    </div>
  );
};
