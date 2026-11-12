import React from 'react';
import { BookOpen, RefreshCw, AlertTriangle, ShieldCheck } from 'lucide-react';
import { HealthResponse } from '../../types/api';

interface HeaderProps {
  health: HealthResponse | null;
  healthLoading: boolean;
  healthError: string | null;
  onRefreshHealth: () => void;
}

export const Header: React.FC<HeaderProps> = ({
  health,
  healthLoading,
  healthError,
  onRefreshHealth,
}) => {
  return (
    <header className="h-16 border-b border-obsidian-750 bg-obsidian-900/90 backdrop-blur-md px-6 flex items-center justify-between sticky top-0 z-30">
      {/* Brand & Crest */}
      <div className="flex items-center space-x-3.5">
        <div className="w-9 h-9 rounded-md bg-gradient-to-br from-gold-600/30 to-obsidian-850 border border-gold-500/40 flex items-center justify-center shadow-gold-glow">
          <BookOpen className="w-5 h-5 text-gold-400" />
        </div>
        <div>
          <div className="flex items-center space-x-2">
            <h1 className="text-lg font-bold font-serif tracking-wider text-vellum-50">THE RELAY</h1>
            <span className="text-[10px] font-mono uppercase px-1.5 py-0.5 rounded border border-gold-600/30 bg-gold-900/20 text-gold-400">
              v1.2.0
            </span>
          </div>
          <p className="text-xs text-vellum-400 tracking-wide font-sans">
            Grounded Research Assistant &bull;{' '}
            {health ? `${health.papers_loaded} Indexed Papers` : 'Live Corpus'}
          </p>
        </div>
      </div>

      {/* Backend Live Status Indicator */}
      <div className="flex items-center space-x-4">
        <div className="hidden md:flex items-center space-x-2 text-xs font-mono">
          <span className="text-vellum-500">Corpus:</span>
          {health ? (
            <span className="text-gold-300 bg-obsidian-800 px-2 py-0.5 rounded border border-gold-500/20">
              {health.total_chunks} Chunks ({health.papers_loaded} Papers)
            </span>
          ) : (
            <span className="text-vellum-500 bg-obsidian-800 px-2 py-0.5 rounded border border-obsidian-700">
              Connecting...
            </span>
          )}
        </div>

        {/* Real Live Backend Health Pill */}
        <div className="flex items-center space-x-2">
          {healthLoading ? (
            <div className="flex items-center space-x-1.5 px-3 py-1 rounded-full bg-academic-amber/15 border border-academic-amber/30 text-amber-300 text-xs font-medium">
              <RefreshCw className="w-3.5 h-3.5 animate-spin text-amber-400" />
              <span>Probing Backend...</span>
            </div>
          ) : health?.status === 'healthy' ? (
            <div className="flex items-center space-x-1.5 px-3 py-1 rounded-full bg-emerald-950/40 border border-emerald-500/40 text-emerald-300 text-xs font-medium">
              <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
              <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />
              <span>
                Backend Connected
                {health.provider?.primary_provider
                  ? ` · ${health.provider.primary_provider}`
                  : ''}
              </span>
            </div>
          ) : (
            <div
              className="flex items-center space-x-1.5 px-3 py-1 rounded-full bg-academic-crimson/20 border border-red-500/40 text-red-300 text-xs font-medium cursor-pointer hover:bg-academic-crimson/30 transition-colors"
              onClick={onRefreshHealth}
              title={healthError || 'Backend unreachable'}
            >
              <AlertTriangle className="w-3.5 h-3.5 text-red-400" />
              <span>Backend Disconnected</span>
            </div>
          )}

          <button
            onClick={onRefreshHealth}
            disabled={healthLoading}
            className="p-1.5 rounded text-vellum-400 hover:text-gold-300 hover:bg-obsidian-800 border border-transparent hover:border-gold-500/20 transition-all"
            title="Refresh Health Status"
          >
            <RefreshCw className={`w-4 h-4 ${healthLoading ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>
    </header>
  );
};
