import React from 'react';
import {
  MessageSquare,
  Network,
  Library,
  Upload,
  Search,
  Settings,
  Database,
  Cpu,
  Layers,
} from 'lucide-react';
import { HealthResponse, NavigationTab } from '../../types/api';

interface SidebarProps {
  activeTab: NavigationTab;
  onTabChange: (tab: NavigationTab) => void;
  health: HealthResponse | null;
}

interface NavItem {
  id: NavigationTab;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  isSupported: boolean;
  badge?: string;
}

const navItems: NavItem[] = [
  {
    id: 'chat',
    label: 'Chat & Synthesis',
    icon: MessageSquare,
    isSupported: true,
  },
  {
    id: 'search',
    label: 'BM25 Search',
    icon: Search,
    isSupported: true,
  },
  {
    id: 'library',
    label: 'Corpus Library',
    icon: Library,
    isSupported: true,
  },
  {
    id: 'graph',
    label: 'Knowledge Graph',
    icon: Network,
    isSupported: false,
    badge: 'Pending',
  },
  {
    id: 'upload',
    label: 'Upload Papers',
    icon: Upload,
    isSupported: false,
    badge: 'Pending',
  },
  {
    id: 'settings',
    label: 'Settings',
    icon: Settings,
    isSupported: true,
  },
];

export const Sidebar: React.FC<SidebarProps> = ({ activeTab, onTabChange, health }) => {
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

                  {item.badge && (
                    <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-obsidian-950 text-vellum-500 border border-obsidian-750">
                      {item.badge}
                    </span>
                  )}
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
              {health?.papers_loaded ?? 3} papers
            </span>
          </div>
          <div className="space-y-1.5 px-1">
            <div className="p-2 rounded bg-obsidian-850/50 border border-obsidian-800 text-xs">
              <div className="font-medium text-vellum-200 truncate">Attention Is All You Need</div>
              <div className="text-[10px] text-vellum-500 font-mono">arXiv:1706.03762 &bull; v7</div>
            </div>
            <div className="p-2 rounded bg-obsidian-850/50 border border-obsidian-800 text-xs">
              <div className="font-medium text-vellum-200 truncate">Moshi: Real-Time Dialogue</div>
              <div className="text-[10px] text-vellum-500 font-mono">arXiv:2410.00037 &bull; v1</div>
            </div>
            <div className="p-2 rounded bg-obsidian-850/50 border border-obsidian-800 text-xs">
              <div className="font-medium text-vellum-200 truncate">Dynamic Chunking</div>
              <div className="text-[10px] text-vellum-500 font-mono">arXiv:2507.07955 &bull; v2</div>
            </div>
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
          <span className="font-mono text-gold-300">{health?.total_chunks ?? 210} Chunks</span>
        </div>
        <div className="flex items-center justify-between text-vellum-400">
          <span className="flex items-center space-x-1.5">
            <Cpu className="w-3.5 h-3.5 text-gold-500" />
            <span>LLM Backbone</span>
          </span>
          <span className="font-mono text-vellum-300 text-[11px] truncate max-w-[100px]" title="openai/gpt-oss-20b">
            gpt-oss-20b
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
