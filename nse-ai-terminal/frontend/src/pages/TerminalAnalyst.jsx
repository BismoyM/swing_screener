import { useState, useRef, useEffect } from "react";
import { useQuery, useMutation } from "@tanstack/react-query";
import { endpoints } from "../lib/api";
import {
  MessagesSquare,
  Send,
  ShieldCheck,
  ShieldAlert,
  Sparkles,
  User,
  AlertTriangle,
  CornerDownLeft,
} from "lucide-react";

function BackendPill({ backend }) {
  const connected = !!backend?.connected;
  return (
    <div
      className="flex items-center gap-2 px-2.5 h-8 border border-white/[0.08] rounded-sm text-[10px] tracking-[0.14em] uppercase text-slate-400"
      data-testid="analyst-backend"
    >
      <span className={`freshness-dot ${connected ? "green" : "amber"}`} />
      <span className="font-mono text-slate-300">{backend?.label || "Backend status"}</span>
    </div>
  );
}

function Citations({ items }) {
  if (!items || !items.length) return null;
  return (
    <div className="mt-2 flex flex-wrap items-center gap-1.5">
      <span className="text-[9px] tracking-[0.14em] uppercase text-slate-600 mr-0.5">grounded in</span>
      {items.map((c, i) => (
        <span
          key={i}
          className="text-[10px] px-1.5 py-0.5 rounded border border-white/[0.08] text-slate-400 font-mono"
          title={c.ref}
        >
          {c.label}
        </span>
      ))}
    </div>
  );
}

function Message({ m }) {
  const isUser = m.role === "user";
  if (isUser) {
    return (
      <div className="flex justify-end gap-2" data-testid="analyst-msg-user">
        <div className="max-w-[80%] rounded-lg rounded-tr-sm bg-[var(--accent-cyan)]/[0.10] border border-[var(--accent-cyan)]/25 px-3 py-2 text-[13px] text-slate-100 leading-relaxed whitespace-pre-wrap">
          {m.text}
        </div>
        <div className="mt-0.5 h-6 w-6 shrink-0 rounded-sm bg-white/[0.05] border border-white/[0.08] flex items-center justify-center">
          <User size={13} className="text-slate-400" />
        </div>
      </div>
    );
  }
  return (
    <div className="flex justify-start gap-2" data-testid="analyst-msg-assistant">
      <div className={`mt-0.5 h-6 w-6 shrink-0 rounded-sm border flex items-center justify-center ${m.refused ? "bg-warn/10 border-warn/30" : "bg-white/[0.04] border-white/[0.08]"}`}>
        {m.refused ? <ShieldCheck size={13} className="text-warn" /> : <Sparkles size={13} className="accent-violet" />}
      </div>
      <div className={`max-w-[80%] rounded-lg rounded-tl-sm px-3 py-2 text-[13px] leading-relaxed whitespace-pre-wrap border ${m.refused ? "bg-warn/[0.05] border-warn/20 text-slate-200" : "bg-white/[0.03] border-white/[0.07] text-slate-200"}`}>
        {m.title && !m.refused && (
          <div className="text-[10px] tracking-[0.14em] uppercase text-slate-500 mb-1">{m.title}</div>
        )}
        {m.text}
        <Citations items={m.citations} />
      </div>
    </div>
  );
}

export default function TerminalAnalyst() {
  const { data: intro, isLoading } = useQuery({ queryKey: ["analyst-intro"], queryFn: endpoints.analystIntro });
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const scrollRef = useRef(null);

  const chat = useMutation({
    mutationFn: (message) =>
      endpoints.analystChat({
        message,
        history: messages.map((m) => ({ role: m.role, content: m.text })),
      }),
    onSuccess: (res) => {
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          text: res.reply,
          citations: res.citations,
          refused: res.refused,
          title: res.title,
        },
      ]);
    },
    onError: () => {
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          text: "I couldn't reach the analyst service just now. The backend may be offline — try again in a moment.",
          refused: false,
        },
      ]);
    },
  });

  useEffect(() => {
    if (scrollRef.current) scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
  }, [messages, chat.isPending]);

  const send = (text) => {
    const msg = (text ?? input).trim();
    if (!msg || chat.isPending) return;
    setMessages((prev) => [...prev, { role: "user", text: msg }]);
    setInput("");
    chat.mutate(msg);
  };

  const onKeyDown = (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      send();
    }
  };

  if (isLoading || !intro) return <div className="p-4"><div className="h-96 terminal-panel animate-pulse" /></div>;

  const empty = messages.length === 0;

  return (
    <div className="p-4 min-h-full" data-testid="analyst-page">
      {/* Header — AI RESEARCH AGENT eyebrow + title + description (matches spec) */}
      <div className="flex items-start justify-between gap-3 mb-4 stagger-in">
        <div>
          <div className="text-[10px] tracking-[0.2em] uppercase text-slate-500 mb-1">AI Research Agent</div>
          <h1 className="text-2xl font-medium tracking-tight text-white">{intro.title}</h1>
          <p className="text-[13px] text-slate-500 mt-1 max-w-2xl leading-relaxed">{intro.description}</p>
        </div>
        <BackendPill backend={intro.backend} />
      </div>

      {/* Full-width grounding/safety banner */}
      {intro.banner && (
        <div
          className="mb-4 flex items-start gap-2 rounded-md border border-[rgba(245,158,11,0.30)] bg-[rgba(245,158,11,0.08)] px-3 py-2.5"
          data-testid="analyst-banner"
        >
          <ShieldAlert size={15} className="text-warn mt-0.5 shrink-0" />
          <span className="text-[12px] text-slate-300 leading-relaxed">{intro.banner}</span>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Chat column */}
        <div className="lg:col-span-8 terminal-panel flex flex-col" style={{ height: "70vh" }} data-testid="analyst-chat">
          <div ref={scrollRef} className="flex-1 overflow-y-auto p-4 space-y-3">
            {empty ? (
              <div className="h-full flex flex-col items-center justify-center text-center px-6">
                <div className="h-11 w-11 rounded-md bg-[var(--accent-cyan)]/[0.08] border border-[var(--accent-cyan)]/25 flex items-center justify-center mb-3">
                  <MessagesSquare size={20} className="accent-cyan" />
                </div>
                <div className="text-[15px] font-semibold text-white mb-1">Open the live analyst chat</div>
                <p className="text-[12px] text-slate-400 leading-relaxed max-w-md">
                  Ask about the terminal workflow, evidence boundaries, backend readiness, or the
                  human-approval rules. Answers are grounded in the terminal — the analyst won't
                  invent data or place trades.
                </p>
                <div className="mt-4 flex flex-wrap justify-center gap-2 max-w-lg">
                  {intro.suggestions?.map((s) => (
                    <button
                      key={s}
                      onClick={() => send(s)}
                      className="px-2.5 py-1.5 text-[11px] rounded border border-white/[0.08] text-slate-300 hover:text-white hover:border-white/25 hover:bg-[var(--bg-elevated)] transition-colors"
                      data-testid="analyst-suggestion"
                    >
                      {s}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              messages.map((m, i) => <Message key={i} m={m} />)
            )}
            {chat.isPending && (
              <div className="flex justify-start gap-2" data-testid="analyst-typing">
                <div className="mt-0.5 h-6 w-6 shrink-0 rounded-sm bg-white/[0.04] border border-white/[0.08] flex items-center justify-center">
                  <Sparkles size={13} className="accent-violet" />
                </div>
                <div className="rounded-lg rounded-tl-sm bg-white/[0.03] border border-white/[0.07] px-3 py-2.5">
                  <span className="analyst-dots flex gap-1">
                    <span className="h-1.5 w-1.5 rounded-full bg-slate-500 animate-pulse" />
                    <span className="h-1.5 w-1.5 rounded-full bg-slate-500 animate-pulse" style={{ animationDelay: "0.15s" }} />
                    <span className="h-1.5 w-1.5 rounded-full bg-slate-500 animate-pulse" style={{ animationDelay: "0.3s" }} />
                  </span>
                </div>
              </div>
            )}
          </div>

          {/* Input */}
          <div className="border-t border-white/[0.07] p-3">
            <div className="flex items-end gap-2">
              <textarea
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={onKeyDown}
                rows={1}
                placeholder="Ask Terminal Analyst about the workflow, evidence, backend or risk rules…"
                className="flex-1 resize-none bg-black/30 border border-white/[0.08] rounded px-3 py-2 text-[13px] text-white placeholder:text-slate-600 focus:outline-none focus:border-white/25 max-h-32"
                data-testid="analyst-input"
              />
              <button
                onClick={() => send()}
                disabled={!input.trim() || chat.isPending}
                className="flex items-center gap-1.5 px-3 h-9 rounded border border-cyan-400/40 text-cyan-300 hover:bg-cyan-400/10 disabled:opacity-40 disabled:cursor-not-allowed transition-colors text-[12px] shrink-0"
                data-testid="analyst-send"
              >
                <Send size={13} /> Send
              </button>
            </div>
            <div className="flex items-center gap-1 mt-1.5 text-[10px] text-slate-600">
              <CornerDownLeft size={11} /> Enter to send · Shift+Enter for a new line
            </div>
          </div>
        </div>

        {/* Side column: capabilities + safety */}
        <div className="lg:col-span-4 space-y-4">
          <div className="terminal-panel p-4" data-testid="analyst-capabilities">
            <div className="text-[10px] tracking-[0.18em] uppercase text-slate-500 mb-3">What I can do</div>
            <ul className="space-y-2">
              {intro.capabilities?.map((c, i) => (
                <li key={i} className="flex items-start gap-2 text-[12px] text-slate-300 leading-relaxed">
                  <Sparkles size={13} className="accent-cyan mt-0.5 shrink-0" />
                  <span>{c}</span>
                </li>
              ))}
            </ul>
          </div>

          <div className="terminal-panel p-4 border-[rgba(245,158,11,0.25)]" data-testid="analyst-safety">
            <div className="flex items-center gap-2 mb-2">
              <AlertTriangle size={14} className="text-warn" />
              <div className="text-[11px] font-semibold text-warn">Grounding & safety</div>
            </div>
            <ul className="space-y-1.5">
              {intro.safety?.map((s, i) => (
                <li key={i} className="flex items-start gap-2 text-[11px] text-slate-400 leading-relaxed">
                  <ShieldCheck size={12} className="text-warn mt-0.5 shrink-0" />
                  <span>{s}</span>
                </li>
              ))}
            </ul>
            <p className="text-[10px] text-slate-500 leading-relaxed mt-3 border-t border-white/[0.06] pt-2">{intro.disclaimer}</p>
          </div>
        </div>
      </div>
    </div>
  );
}
