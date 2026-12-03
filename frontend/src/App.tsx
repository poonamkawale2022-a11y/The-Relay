import React, { useState, useEffect, useCallback } from 'react';
import { Header } from './components/layout/Header';
import { Sidebar } from './components/layout/Sidebar';
import { ChatView } from './components/views/ChatView';
import { ExtractorView } from './components/views/ExtractorView';
import { SearchView } from './components/views/SearchView';
import { LibraryView } from './components/views/LibraryView';
import { UploadPapersView } from './components/views/UploadPapersView';
import { SettingsView } from './components/views/SettingsView';
import { apiService } from './services/api';
import {
  AskResponse,
  ChatMessage,
  HealthResponse,
  NavigationTab,
  QueryMode,
  StreamStatus,
} from './types/api';

export const App: React.FC = () => {
  const [activeTab, setActiveTab] = useState<NavigationTab>('chat');
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthLoading, setHealthLoading] = useState<boolean>(true);
  const [healthError, setHealthError] = useState<string | null>(null);

  // Chat State
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [isLoading, setIsLoading] = useState<boolean>(false);

  // Corpus refresh coordination between Upload, Library, Sidebar, and Header
  const [libraryRefreshKey, setLibraryRefreshKey] = useState<number>(0);
  const [extractPaperId, setExtractPaperId] = useState<string | null>(null);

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

    const updateMessage = (
      updater: (message: ChatMessage) => ChatMessage
    ) => {
      setMessages((prev) =>
        prev.map((msg) => (msg.id === messageId ? updater(msg) : msg))
      );
    };

    try {
      if (mode === 'ask') {
        let streamedAnswer = '';

        await apiService.askStream(
          { question, top_k: topK },
          {
            onStatus: (status: StreamStatus) => {
              updateMessage((msg) => ({
                ...msg,
                streamStatus: status,
                streamProvider:
                  status.provider === 'stand-in'
                    ? 'stand-in'
                    : status.provider ?? msg.streamProvider,
                streamQueueWaitMs:
                  status.queue_wait_ms ?? msg.streamQueueWaitMs,
              }));
            },
            onToken: (text: string) => {
              streamedAnswer += text;
              updateMessage((msg) => ({
                ...msg,
                streamAnswer: streamedAnswer,
              }));
            },
            onComplete: (data: AskResponse) => {
              updateMessage((msg) => ({
                ...msg,
                isLoading: false,
                askResponse: data,
                streamStatus: undefined,
                streamAnswer: undefined,
                streamProvider: data.provider ?? null,
                streamFallbackUsed: data.fallback_used ?? false,
                streamRetryCount: data.retry_count ?? 0,
                streamQueueWaitMs: data.queue_wait_ms ?? null,
              }));
            },
          }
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

  const handleUploadComplete = useCallback(() => {
    setLibraryRefreshKey((key) => key + 1);
    void checkHealth();
  }, [checkHealth]);

  const handleAskAboutPaper = (sampleQuery: string) => {
    setActiveTab('chat');
    handleSendMessage(sampleQuery, 'ask', 5);
  };

  const handleExtractPaper = (paperId: string) => {
    setExtractPaperId(paperId);
    setActiveTab('extract');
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
        <Sidebar
          activeTab={activeTab}
          onTabChange={setActiveTab}
          health={health}
          refreshKey={libraryRefreshKey}
        />

        <main className="flex-1 flex overflow-hidden bg-obsidian-950">
          {activeTab === 'chat' && (
            <ChatView
              messages={messages}
              onSendMessage={handleSendMessage}
              isLoading={isLoading}
              onClearHistory={handleClearHistory}
            />
          )}

          {activeTab === 'extract' && (
            <ExtractorView initialPaperId={extractPaperId} />
          )}

          {activeTab === 'search' && <SearchView />}

          {activeTab === 'library' && (
            <LibraryView
              onAskAboutPaper={handleAskAboutPaper}
              onExtractPaper={handleExtractPaper}
              refreshKey={libraryRefreshKey}
            />
          )}

          {activeTab === 'upload' && <UploadPapersView onUploadComplete={handleUploadComplete} />}

          {activeTab === 'settings' && (
            <SettingsView health={health} onRefreshHealth={checkHealth} />
          )}
        </main>
      </div>
    </div>
  );
};

export default App;
