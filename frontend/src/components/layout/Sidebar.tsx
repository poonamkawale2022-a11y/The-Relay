import React, { useEffect, useState } from 'react';
import {
  MessageSquare,
  Library,
  Upload,
  Search,
  Settings,
  Database,
  Cpu,
  Layers,
  Loader2,
  FileText,
} from 'lucide-react';
import { apiService } from '../../services/api';
import { HealthResponse, NavigationTab, PaperLibraryItem } from '../../types/api';

interface SidebarProps {
  activeTab: NavigationTab;
  onTabChange: (tab: NavigationTab) => void;
  health: HealthResponse | null;
  refreshKey?: number;
}

interface NavItem {
  id: NavigationTab;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
}

const navItems: NavItem[] = [
  {
    id: 'chat',
    label: 'Chat & Synthesis',
    icon: MessageSquare,
  },
  {
    id: 'extract',
    label: 'Structured Extract',
    icon: FileText,
  },
  {
    id: 'search',
    label: 'BM25 Search',
    icon: Search,
  },
  {
    id: 'library',
    label: 'Corpus Library',
    icon: Library,
  },
  {
    id: 'upload',
    label: 'Upload Papers',
    icon: Upload,
  },
  {
    id: 'settings',
    label: 'Settings',
    icon: Settings,
  },
];

export const Sidebar: React.FC<SidebarProps> = ({
  activeTab,
  onTabChange,
  health,
  refreshKey = 0,
}) => {
  const [papers, setPapers] = useState<PaperLibraryItem[]>([]);
  const [papersLoading, setPapersLoading] = useState(true);
  const [papersError, setPapersError] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setPapersLoading(true);
    setPapersError(false);

    apiService
      .getPapers()
      .then((response) => {
        if (!cancelled) setPapers(response.papers);
      })
      .catch(() => {
        if (!cancelled) {
          setPapers([]);
          setPapersError(true);
        }
      })
      .finally(() => {
        if (!cancelled) setPapersLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [refreshKey]);

  const paperCount = papers.length > 0 ? papers.length : health?.papers_loaded ?? 0;

  return (
    <aside className="w-64 border-r border-obsidian-750 bg-obsidian-900/95 flex flex-col justify-between shrink-0 select-none">
      {/* Navigation Links */}
      <div className="p-4 space-y-6">
        <div>
          <div className="px-3 mb-2 text-[10px] font-mono uppercase tracking-wider text-vellum-500">
            Research Console
          </div>
          <nav className="space-y-1">
            {navItems.map((item) => {
              const Icon = item.icon;
              const isActive = activeTab === item.id;
              return (
                <button
                  key={item.id}
                  onClick={() => onTabChange(item.id)}
                  className={`w-full flex items-center justify-between px-3 py-2.5 rounded-lg text-sm transition-all duration-200 group ${
                    isActive
                      ? 'bg-obsidian-800 text-gold-300 border border-gold-500/30 shadow-academic-sm font-medium'
                      : 'text-vellum-300 hover:text-vellum-100 hover:bg-obsidian-850/60 border border-transparent'
                  }`}
                >
                  <div className="flex items-center space-x-3">
                    <Icon
                      className={`w-4 h-4 transition-colors ${
                        isActive ? 'text-gold-400' : 'text-vellum-500 group-hover:text-gold-400/80'
                      }`}
                    />
                    <span>{item.label}</span>
                  </div>
                </button>
              );
            })}
          </nav>
        </div>

        {/* Papers in Corpus (Live) */}
        <div>
          <div className="px-3 mb-2 flex items-center justify-between">
            <span className="text-[10px] font-mono uppercase tracking-wider text-vellum-500">
              Active Corpus
            </span>
            <span className="text-[10px] font-mono text-gold-400">
              {papersLoading ? (
                <Loader2 className="w-3 h-3 animate-spin" />
              ) : (
                `${paperCount} papers`
              )}
            </span>
          </div>
          <div className="space-y-1.5 px-1 max-h-56 overflow-y-auto pr-1">
            {papersLoading ? (
              <div className="p-2 rounded bg-obsidian-850/50 border border-obsidian-800 text-xs text-vellum-500">
                Loading corpus...
              </div>
            ) : papersError ? (
              <div className="p-2 rounded bg-obsidian-850/50 border border-obsidian-800 text-xs text-vellum-500">
                Corpus list unavailable
              </div>
            ) : papers.length === 0 ? (
              <div className="p-2 rounded bg-obsidian-850/50 border border-obsidian-800 text-xs text-vellum-500">
                No indexed papers
              </div>
            ) : (
              papers.map((paper) => (
                <div
                  key={paper.paper_id}
                  className="p-2 rounded bg-obsidian-850/50 border border-obsidian-800 text-xs"
                >
                  <div className="font-medium text-vellum-200 truncate" title={paper.title}>
                    {paper.title}
                  </div>
                  <div className="text-[10px] text-vellum-500 font-mono truncate">
                    {paper.arxiv_id ? `arXiv:${paper.arxiv_id}` : paper.filename}
                    {paper.version ? ` • v${paper.version}` : ''}
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>

      {/* Footer Info / Specs */}
      <div className="p-4 border-t border-obsidian-800 bg-obsidian-950/40 text-xs space-y-2">
        <div className="flex items-center justify-between text-vellum-400">
          <span className="flex items-center space-x-1.5">
            <Database className="w-3.5 h-3.5 text-gold-500" />
            <span>BM25 Index</span>
          </span>
          <span className="font-mono text-gold-300">
            {health ? `${health.total_chunks} Chunks` : '—'}
          </span>
        </div>
        <div className="flex items-center justify-between text-vellum-400">
          <span className="flex items-center space-x-1.5">
            <Cpu className="w-3.5 h-3.5 text-gold-500" />
            <span>LLM Backbone</span>
          </span>
          <span
            className="font-mono text-vellum-300 text-[11px] truncate max-w-[100px]"
            title={
              health?.provider?.primary_provider === 'stand-in'
                ? health.provider.standin_model
                : health?.model ?? 'openai/gpt-oss-20b'
            }
          >
            {health?.provider?.primary_provider === 'stand-in'
              ? 'stand-in'
              : health?.model
                ? health.model.split('/').pop()
                : 'gpt-oss-20b'}
          </span>
        </div>
        <div className="flex items-center justify-between text-vellum-400">
          <span className="flex items-center space-x-1.5">
            <Layers className="w-3.5 h-3.5 text-gold-500" />
            <span>Chunk Budget</span>
          </span>
          <span className="font-mono text-vellum-300 text-[11px]">400 / 60 ovlp</span>
        </div>
      </div>
    </aside>
  );
};
