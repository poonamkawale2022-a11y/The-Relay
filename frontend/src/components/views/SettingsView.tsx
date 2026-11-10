import React, { useState } from 'react';
import { Settings, Server, Cpu, Database, RefreshCw } from 'lucide-react';
import { HealthResponse } from '../../types/api';
import { apiService } from '../../services/api';

interface SettingsViewProps {
  health: HealthResponse | null;
  onRefreshHealth: () => void;
}

export const SettingsView: React.FC<SettingsViewProps> = ({ health, onRefreshHealth }) => {
  const [probeResult, setProbeResult] = useState<string | null>(null);
  const [probeLoading, setProbeLoading] = useState(false);

  const runDiagnostics = async () => {
    setProbeLoading(true);
    setProbeResult(null);
    onRefreshHealth();
    try {
      const [h, root] = await Promise.all([apiService.getHealth(), apiService.getHome()]);
      setProbeResult(
        JSON.stringify(
          {
            root_endpoint: root,
            health_endpoint: h,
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
              <span className="text-vellum-400">FastAPI Host:</span>
              <span className="font-mono text-vellum-200">http://127.0.0.1:8000</span>
            </div>
            <div className="flex justify-between py-1 border-b border-obsidian-800">
              <span className="text-vellum-400">Vite Reverse Proxy:</span>
              <span className="font-mono text-emerald-400">/api &rarr; http://127.0.0.1:8000</span>
            </div>
            <div className="flex justify-between py-1 border-b border-obsidian-800">
              <span className="text-vellum-400">FastAPI Version:</span>
              <span className="font-mono text-vellum-200">1.2.0</span>
            </div>
            <div className="flex justify-between py-1">
              <span className="text-vellum-400">Connection Status:</span>
              <span className="font-mono text-emerald-400">{health?.status || 'Active'}</span>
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
              <span className="font-mono text-gold-300">openai/gpt-oss-20b</span>
            </div>
            <div className="flex justify-between py-1 border-b border-obsidian-800">
              <span className="text-vellum-400">Provider:</span>
              <span className="font-mono text-vellum-200">Groq API</span>
            </div>
            <div className="flex justify-between py-1 border-b border-obsidian-800">
              <span className="text-vellum-400">Max Completion Tokens:</span>
              <span className="font-mono text-vellum-200">2048</span>
            </div>
            <div className="flex justify-between py-1">
              <span className="text-vellum-400">Grounding Mode:</span>
              <span className="font-mono text-emerald-400">Strict Non-Hallucinatory</span>
            </div>
          </div>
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
            <div className="flex justify-between py-1">
              <span className="text-vellum-400">Exact Title Match Boost:</span>
              <span className="font-mono text-gold-300">+2.00 weight</span>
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
              <span className="font-mono text-gold-300">{health?.total_chunks ?? 210}</span>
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
