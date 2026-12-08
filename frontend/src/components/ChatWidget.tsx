import React, { useState, useEffect, useRef } from 'react';
import {
  MessageSquare,
  X,
  Send,
  Sparkles,
  Bot,
  ShieldCheck,
} from 'lucide-react';
import { api } from '../services/api';
import { useTranslation } from '../i18n/useTranslation';
import { ChatMessage } from '../types';

const makeTimestamp = () => new Date().toISOString();

const renderInlineFormatting = (line: string): React.ReactNode[] => {
  const parts = line.split(/(\*\*[^*]+\*\*|`[^`]+`|\*[^*]+\*)/g);
  return parts.map((part, idx) => {
    if (part.startsWith('**') && part.endsWith('**')) {
      return <strong key={idx} className="font-semibold text-white">{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith('`') && part.endsWith('`')) {
      return (
        <code key={idx} className="px-1 py-0.5 rounded bg-slate-800 text-cyan-300 font-mono text-[11px]">
          {part.slice(1, -1)}
        </code>
      );
    }
    if (part.startsWith('*') && part.endsWith('*') && part.length > 2) {
      return <em key={idx} className="italic text-slate-400">{part.slice(1, -1)}</em>;
    }
    return <React.Fragment key={idx}>{part}</React.Fragment>;
  });
};

const FormattedMessage: React.FC<{ content: string }> = ({ content }) => {
  // Split into fenced code blocks and regular markdown blocks
  const segments = content.split(/(```[\s\S]*?```)/g);
  return (
    <div className="space-y-1.5 break-words">
      {segments.map((seg, segIdx) => {
        if (seg.startsWith('```') && seg.endsWith('```')) {
          const inner = seg.slice(3, -3).replace(/^[a-zA-Z0-9_+-]*\n/, '');
          return (
            <pre
              key={segIdx}
              className="p-2.5 rounded-xl bg-slate-950 border border-slate-800 text-[11px] font-mono text-cyan-200 overflow-x-auto my-1"
            >
              <code>{inner.trimEnd()}</code>
            </pre>
          );
        }
        const lines = seg.split('\n');
        return lines.map((rawLine, idx) => {
          const key = `${segIdx}-${idx}`;
          const line = rawLine.trimEnd();
          if (!line.trim()) {
            return <div key={key} className="h-1" />;
          }
          if (line.startsWith('### ')) {
            return (
              <h4 key={key} className="font-bold text-cyan-300 text-xs pt-0.5">
                {renderInlineFormatting(line.slice(4))}
              </h4>
            );
          }
          if (/^\s*-\s+/.test(line)) {
            const indent = line.startsWith('  ') ? 'pl-5' : 'pl-3';
            return (
              <div key={key} className={`flex items-start gap-1.5 ${indent}`}>
                <span className="text-cyan-400 mt-0.5">•</span>
                <span>{renderInlineFormatting(line.replace(/^\s*-\s+/, ''))}</span>
              </div>
            );
          }
          return <p key={key}>{renderInlineFormatting(line)}</p>;
        });
      })}
    </div>
  );
};

export const ChatWidget: React.FC = () => {
  const { t, language } = useTranslation();
  const [isOpen, setIsOpen] = useState(false);
  const [inputMessage, setInputMessage] = useState('');
  const [conversationId] = useState<string>(() => {
    const existing = sessionStorage.getItem('gyan_chat_cid');
    if (existing) return existing;
    const created = `chat_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
    sessionStorage.setItem('gyan_chat_cid', created);
    return created;
  });
  const [messages, setMessages] = useState<ChatMessage[]>(() => [
    {
      role: 'assistant',
      message: t.chat.greeting,
      intent: 'greeting',
      source_mode: 'hybrid',
      created_at: makeTimestamp()
    }
  ]);
  const [loading, setLoading] = useState(false);
  const [customSuggestions, setCustomSuggestions] = useState<{ lang: 'en' | 'kn'; items: string[] } | null>(null);
  const suggestions =
    customSuggestions && customSuggestions.lang === language
      ? customSuggestions.items
      : t.chat.defaultSuggestions;

  const messagesEndRef = useRef<HTMLDivElement>(null);

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  };

  useEffect(() => {
    if (isOpen) {
      scrollToBottom();
    }
  }, [messages, isOpen]);

  const handleSend = async (textToSend?: string) => {
    const text = (textToSend || inputMessage).trim();
    if (!text || loading) return;

    setInputMessage('');
    const newMsg: ChatMessage = {
      role: 'user',
      message: text,
      created_at: makeTimestamp()
    };
    setMessages(prev => [...prev, newMsg]);
    setLoading(true);

    try {
      const res = await api.sendChatMessage(text, conversationId, language);
      const botMsg: ChatMessage = {
        role: 'assistant',
        message: res.reply,
        intent: res.intent,
        source_mode: res.source_mode || 'database',
        created_at: makeTimestamp()
      };
      setMessages(prev => [...prev, botMsg]);
      if (res.suggested_questions && res.suggested_questions.length > 0) {
        setCustomSuggestions({ lang: language, items: res.suggested_questions });
      }
    } catch {
      setMessages(prev => [
        ...prev,
        {
          role: 'assistant',
          message: t.chat.errorFallback,
          source_mode: 'general_ai',
          created_at: makeTimestamp()
        }
      ]);
    } finally {
      setLoading(false);
    }
  };

  const getSourceLabel = (mode?: string) => {
    if (mode === 'general_ai') return t.chat.generalAiFoot;
    if (mode === 'hybrid') return t.chat.hybridVerifiedFoot;
    return t.chat.dbVerifiedFoot;
  };

  const getSourceColor = (mode?: string) => {
    if (mode === 'general_ai') return 'text-cyan-400';
    if (mode === 'hybrid') return 'text-teal-300';
    return 'text-emerald-400';
  };

  return (
    <>
      {!isOpen && (
        <button
          type="button"
          onClick={() => setIsOpen(true)}
          className="fixed bottom-6 right-6 z-50 flex items-center gap-2.5 px-4 sm:px-5 py-3.5 gradient-btn text-white rounded-full shadow-2xl hover:scale-105 transition-all text-xs sm:text-sm font-bold border border-cyan-400/30"
          aria-label={t.chat.openAriaLabel}
        >
          <div className="relative">
            <MessageSquare className="w-5 h-5 text-white" />
            <span className="absolute -top-1 -right-1 w-2.5 h-2.5 bg-emerald-400 rounded-full animate-ping"></span>
          </div>
          <span>{t.chat.buttonLabel}</span>
        </button>
      )}

      {isOpen && (
        <div className="fixed bottom-6 right-6 z-50 w-[92vw] sm:w-[420px] h-[580px] max-h-[85vh] glass-card bg-slate-950/95 backdrop-blur-2xl rounded-3xl shadow-2xl border border-slate-700/80 flex flex-col overflow-hidden animate-in fade-in slide-in-from-bottom-5 duration-300">
          {/* Header */}
          <div className="bg-slate-900 border-b border-slate-800 text-white px-5 py-4 flex items-center justify-between">
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-xl bg-gradient-to-tr from-cyan-500 to-blue-600 flex items-center justify-center text-white shadow-md shadow-cyan-500/20 shrink-0">
                <Bot className="w-5 h-5" />
              </div>
              <div>
                <h3 className="text-sm font-bold flex items-center gap-2 flex-wrap">
                  <span>{t.chat.title}</span>
                  <span className="text-[10px] bg-emerald-950 text-emerald-300 border border-emerald-500/40 px-2 py-0.5 rounded-full font-semibold">
                    {t.chat.verifiedBadge}
                  </span>
                </h3>
                <p className="text-[11px] text-slate-400">
                  {t.chat.subtitle}
                </p>
              </div>
            </div>
            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => setIsOpen(false)}
                className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 transition-colors"
                title={t.chat.closeTitle}
                aria-label={t.chat.closeTitle}
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          </div>

          {/* Messages Body */}
          <div className="flex-1 p-4 overflow-y-auto space-y-3.5 text-xs bg-slate-950/60">
            {messages.map((m, idx) => (
              <div
                key={idx}
                className={`flex gap-2.5 ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}
              >
                {m.role === 'assistant' && (
                  <div className="w-7 h-7 rounded-lg bg-cyan-950 border border-cyan-500/40 text-cyan-300 flex items-center justify-center shrink-0 mt-0.5">
                    <Bot className="w-4 h-4" />
                  </div>
                )}
                <div
                  className={`max-w-[82%] rounded-2xl px-3.5 py-2.5 leading-relaxed ${
                    m.role === 'user'
                      ? 'bg-blue-600 text-white rounded-tr-xs shadow-md'
                      : 'bg-slate-900/90 border border-slate-800 text-slate-200 rounded-tl-xs shadow-sm'
                  }`}
                >
                  <FormattedMessage content={idx === 0 && m.intent === 'greeting' ? t.chat.greeting : m.message} />
                  {m.role === 'assistant' && (
                    <div className={`mt-1.5 pt-1.5 border-t border-slate-800/80 flex items-center gap-1 text-[10px] font-mono ${getSourceColor(m.source_mode)}`}>
                      <ShieldCheck className="w-3 h-3" />
                      <span>{getSourceLabel(m.source_mode)}</span>
                    </div>
                  )}
                </div>
              </div>
            ))}

            {loading && (
              <div className="flex gap-2.5 justify-start">
                <div className="w-7 h-7 rounded-lg bg-cyan-950 border border-cyan-500/40 text-cyan-300 flex items-center justify-center shrink-0">
                  <Bot className="w-4 h-4" />
                </div>
                <div className="bg-slate-900/90 border border-slate-800 rounded-2xl rounded-tl-xs px-4 py-2.5 text-slate-400 flex items-center gap-2">
                  <div className="w-2 h-2 rounded-full bg-cyan-400 animate-bounce"></div>
                  <div className="w-2 h-2 rounded-full bg-cyan-400 animate-bounce [animation-delay:0.2s]"></div>
                  <div className="w-2 h-2 rounded-full bg-cyan-400 animate-bounce [animation-delay:0.4s]"></div>
                  <span className="text-[11px] text-slate-400 ml-1">{t.chat.searchingRecords}</span>
                </div>
              </div>
            )}
            <div ref={messagesEndRef} />
          </div>

          {/* Suggested Quick Questions */}
          {suggestions.length > 0 && (
            <div className="p-3 bg-slate-900/90 border-t border-slate-800/80 overflow-x-auto">
              <div className="text-[10px] font-bold text-slate-400 uppercase tracking-wider mb-1.5 flex items-center gap-1">
                <Sparkles className="w-3 h-3 text-amber-400" />
                <span>{t.chat.faqTitle}</span>
              </div>
              <div className="flex gap-1.5 flex-wrap">
                {suggestions.map((q, i) => (
                  <button
                    key={i}
                    type="button"
                    onClick={() => handleSend(q)}
                    className="text-[11px] px-2.5 py-1 rounded-lg bg-slate-800 text-slate-300 hover:text-cyan-300 hover:bg-slate-700/80 border border-slate-700 transition-colors text-left"
                  >
                    {q}
                  </button>
                ))}
              </div>
            </div>
          )}

          {/* Input Box Footer */}
          <div className="p-3 bg-slate-950 border-t border-slate-800 flex items-center gap-2">
            <input
              type="text"
              value={inputMessage}
              onChange={(e) => setInputMessage(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && handleSend()}
              placeholder={t.chat.inputPlaceholder}
              className="glass-input flex-1 px-3.5 py-2.5 rounded-xl text-xs text-white placeholder-slate-500 focus:outline-hidden"
            />
            <button
              type="button"
              onClick={() => handleSend()}
              disabled={!inputMessage.trim() || loading}
              className="p-2.5 gradient-btn text-white rounded-xl disabled:opacity-40 shadow-sm"
              aria-label={t.chat.sendAriaLabel}
            >
              <Send className="w-4 h-4" />
            </button>
          </div>
        </div>
      )}
    </>
  );
};
