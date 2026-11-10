import React, { useState, useEffect, useCallback } from 'react';
import { Header } from './components/layout/Header';
import { Sidebar } from './components/layout/Sidebar';
import { ChatView } from './components/views/ChatView';
import { SearchView } from './components/views/SearchView';
import { LibraryView } from './components/views/LibraryView';
import { KnowledgeGraphView } from './components/views/KnowledgeGraphView';
import { UploadPapersView } from './components/views/UploadPapersView';
import { SettingsView } from './components/views/SettingsView';
import { apiService } from './services/api';
import { ChatMessage, HealthResponse, NavigationTab, QueryMode } from './types/api';

export const App: React.FC = () => {
  const [activeTab, setActiveTab] = useState<NavigationTab>('chat');
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthLoading, setHealthLoading] = useState<boolean>(true);
  const [healthError, setHealthError] = useState<string | null>(null);

  // Chat State
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [isLoading, setIsLoading] = useState<boolean>(false);

  // Load real backend health on mount
  const checkHealth = useCallback(async () => {
    setHealthLoading(true);
    setHealthError(null);
    try {
      const data = await apiService.getHealth();
      setHealth(data);
    } catch (err: unknown) {
      setHealth(null);
      setHealthError(err instanceof Error ? err.message : 'Backend unreachable.');
    } finally {
      setHealthLoading(false);
    }
  }, []);

  useEffect(() => {
    checkHealth();
  }, [checkHealth]);

  // Handle Query Submission (Ask or Retrieve)
  const handleSendMessage = async (question: string, mode: QueryMode, topK: number) => {
    const messageId = `msg-${Date.now()}`;
    const userTimestamp = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });

    // 1. Add user message placeholder
    const userMsg: ChatMessage = {
      id: messageId,
      role: 'user',
      timestamp: userTimestamp,
      mode,
      question,
      isLoading: true,
    };

    setMessages((prev) => [...prev, userMsg]);
    setIsLoading(true);

    try {
      if (mode === 'ask') {
        // Query /ask and in parallel fetch raw chunks for text enrichment
        const [askData, retrieveData] = await Promise.all([
          apiService.ask({ question, top_k: topK }),
          apiService.retrieve({ question, top_k: topK }).catch(() => null),
        ]);

        // Enrich citations with chunk text and scores if available
        const enrichedCitations = askData.citations.map((c) => {
          const match = retrieveData?.results.find((r) => r.chunk_id === c.chunk_id);
          return {
            ...c,
            text: match?.text,
            score: match?.score,
          };
        });

        const finalAskData = {
          ...askData,
          citations: enrichedCitations,
        };

        setMessages((prev) =>
          prev.map((msg) =>
            msg.id === messageId
              ? {
                  ...msg,
                  isLoading: false,
                  askResponse: finalAskData,
                }
              : msg
          )
        );
      } else {
        // Mode is BM25 retrieval
        const retrieveData = await apiService.retrieve({ question, top_k: topK });

        setMessages((prev) =>
          prev.map((msg) =>
            msg.id === messageId
              ? {
                  ...msg,
                  isLoading: false,
                  retrieveResponse: retrieveData,
                }
              : msg
          )
        );
      }
    } catch (err: unknown) {
      const errorMessage =
        err instanceof Error ? err.message : 'An unexpected error occurred during execution.';

      setMessages((prev) =>
        prev.map((msg) =>
          msg.id === messageId
            ? {
                ...msg,
                isLoading: false,
                error: errorMessage,
              }
            : msg
        )
      );
    } finally {
      setIsLoading(false);
    }
  };

  const handleClearHistory = () => {
    setMessages([]);
  };

  const handleAskAboutPaper = (sampleQuery: string) => {
    setActiveTab('chat');
    handleSendMessage(sampleQuery, 'ask', 5);
  };

  return (
    <div className="h-screen w-screen flex flex-col bg-obsidian-950 text-vellum-100 overflow-hidden font-sans">
      {/* Top Academic Header */}
      <Header
        health={health}
        healthLoading={healthLoading}
        healthError={healthError}
        onRefreshHealth={checkHealth}
      />

      {/* Main Split Layout: Sidebar + View Container */}
      <div className="flex-1 flex overflow-hidden">
        <Sidebar activeTab={activeTab} onTabChange={setActiveTab} health={health} />

        <main className="flex-1 flex overflow-hidden bg-obsidian-950">
          {activeTab === 'chat' && (
            <ChatView
              messages={messages}
              onSendMessage={handleSendMessage}
              isLoading={isLoading}
              onClearHistory={handleClearHistory}
            />
          )}

          {activeTab === 'search' && <SearchView />}

          {activeTab === 'library' && <LibraryView onAskAboutPaper={handleAskAboutPaper} />}

          {activeTab === 'graph' && <KnowledgeGraphView />}

          {activeTab === 'upload' && <UploadPapersView />}

          {activeTab === 'settings' && (
            <SettingsView health={health} onRefreshHealth={checkHealth} />
          )}
        </main>
      </div>
    </div>
  );
};

export default App;
