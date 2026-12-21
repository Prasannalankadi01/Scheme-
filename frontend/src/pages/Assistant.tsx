import { motion } from "framer-motion";
import { FileText, Mic, Send, Trash2 } from "lucide-react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import AgentGraph from "../components/AgentGraph";
import { useApp } from "../contexts/AppContext";
import { translateKey } from "../i18n";
import { getLanguageMeta } from "../languages";
import { api } from "../services/api";
import type { Message, ServerEvent } from "../types";
import { resolveSchemeSearchQuery } from "../utils/schemeSearch";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
const Recognition: any = (window as any).SpeechRecognition ?? (window as any).webkitSpeechRecognition;

/** Renders **bold**, *italic*, `code` and bullet lists from the model's markdown-style text. */
function inline(text: string, base: string): ReactNode[] {
  return text
    .split(/(\*\*[^*]+\*\*|`[^`]+`|\*[^*\n]+\*)/g)
    .filter(Boolean)
    .map((part, i) => {
      const key = `${base}-${i}`;
      if (part.length > 4 && part.startsWith("**") && part.endsWith("**")) {
        return <strong key={key}>{part.slice(2, -2)}</strong>;
      }
      if (part.length > 2 && part.startsWith("`") && part.endsWith("`")) {
        const raw = part.slice(1, -1);
        if (/^[a-z]+(_[a-z]+)+$/.test(raw)) {
          const label = raw.replace(/_/g, " ");
          return (
            <span key={key} className="rounded-full bg-amber-400/25 px-2 py-0.5 text-xs font-semibold text-amber-900 dark:text-amber-200">
              {label.charAt(0).toUpperCase() + label.slice(1)}
            </span>
          );
        }
        return <code key={key} className="rounded bg-slate-200 px-1 text-xs dark:bg-white/10">{raw}</code>;
      }
      if (part.length > 2 && part.startsWith("*") && part.endsWith("*")) {
        return <em key={key} className="text-xs opacity-70">{part.slice(1, -1)}</em>;
      }
      return part;
    });
}

function RichText({ text }: { text: string }) {
  const lines = text.split("\n");
  const blocks: ReactNode[] = [];
  let list: string[] = [];
  const flush = (at: number) => {
    if (!list.length) return;
    const items = list;
    blocks.push(
      <ul key={`ul-${at}`} className="list-disc space-y-1.5 pl-5">
        {items.map((li, i) => <li key={i}>{inline(li, `li${at}-${i}`)}</li>)}
      </ul>,
    );
    list = [];
  };
  lines.forEach((line, i) => {
    const bullet = line.match(/^\s*[*-]\s+(.*)$/);
    if (bullet) { list.push(bullet[1]); return; }
    flush(i);
    if (!line.trim()) return;
    const heading = line.match(/^#{1,4}\s+(.*)$/);
    blocks.push(
      heading
        ? <p key={i} className="font-bold">{inline(heading[1], `h${i}`)}</p>
        : <p key={i}>{inline(line, `p${i}`)}</p>,
    );
  });
  flush(lines.length);
  return <div className="space-y-2">{blocks}</div>;
}

export default function Assistant() {
  const { t, lang, profile, messages, setMessages } = useApp();
  const navigate = useNavigate();
  const [input, setInput] = useState("");
  const [events, setEvents] = useState<ServerEvent[]>([]);
  const [busy, setBusy] = useState(false);
  const [listening, setListening] = useState(false);
  const [notice, setNotice] = useState("");
  const abort = useRef<AbortController | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const recognition = useRef<{ stop: () => void } | null>(null);
  const applyBrowseRequest = useRef(0);
  const selectedLang = useRef(lang);
  selectedLang.current = lang;

  useEffect(() => () => {
    applyBrowseRequest.current += 1;
    abort.current?.abort();
    recognition.current?.stop();
  }, []);
  useEffect(() => { if (busy) end.current?.scrollIntoView({ block: "nearest" }); }, [messages, busy]);

  const update = (change: (last: Message) => Message) =>
    setMessages((all) => all.map((m, i) => (i === all.length - 1 ? change(m) : m)));

  async function ask(question: string) {
    const message = question.trim();
    if (!message || busy) return;
    setInput("");

    // Chat command: "apply for <scheme>" opens the guided flow with that scheme selected
    const applyMatch = message.match(/^(?:apply(?:\s+(?:for|to))?|దరఖాస్తు(?:\s+చేయండి)?)\s+(.+)$/i);
    if (applyMatch) {
      const targetQuery = applyMatch[1].trim();
      const requestId = ++applyBrowseRequest.current;
      let requestLang = lang;
      setBusy(true);
      try {
        let query = await resolveSchemeSearchQuery(targetQuery, requestLang);
        if (requestId !== applyBrowseRequest.current) return;
        const translatedLang = selectedLang.current;
        if (translatedLang !== requestLang) {
          requestLang = translatedLang;
          query = await resolveSchemeSearchQuery(targetQuery, requestLang);
          if (requestId !== applyBrowseRequest.current || requestLang !== selectedLang.current) return;
        }
        let res = await api.browseSchemes({
          q: query,
          q_native: requestLang === "en" ? undefined : targetQuery,
          lang: requestLang,
          page: 1,
          page_size: 5,
        });
        const latestLang = selectedLang.current;
        if (latestLang !== requestLang) {
          requestLang = latestLang;
          query = await resolveSchemeSearchQuery(targetQuery, requestLang);
          if (requestId !== applyBrowseRequest.current || requestLang !== selectedLang.current) return;
          res = await api.browseSchemes({
            q: query,
            q_native: requestLang === "en" ? undefined : targetQuery,
            lang: requestLang,
            page: 1,
            page_size: 5,
          });
        }
        if (requestId !== applyBrowseRequest.current || requestLang !== selectedLang.current) return;

        const picked = res.items[0];
        if (picked) {
          setMessages((all) => [
            ...all,
            { role: "user", text: message },
            {
              role: "assistant",
              text: `${translateKey(requestLang, "assistantApplyReply")} ${picked.name}`,
              schemeIds: [picked.id],
            },
          ]);
          navigate(`/apply-flow?scheme=${encodeURIComponent(picked.id)}`);
        } else {
          setMessages((all) => [
            ...all,
            { role: "user", text: message },
            { role: "assistant", text: translateKey(requestLang, "assistantApplyNotFound") },
          ]);
          navigate("/apply-flow");
        }
      } catch {
        if (requestId === applyBrowseRequest.current) {
          setNotice(translateKey(selectedLang.current, "retry"));
        }
      } finally {
        setBusy(false);
      }
      return;
    }

    setEvents([]);
    setNotice("");
    setBusy(true);
    setMessages((all) => [...all, { role: "user", text: message }, { role: "assistant", text: "" }]);
    abort.current = new AbortController();
    try {
      await api.ask({ message, profile, language: lang }, (event) => {
        if (event.type === "agent") setEvents((all) => [...all, event]);
        if (event.type === "notice") setNotice(event.message ?? "");
        if (event.type === "token") update((m) => ({ ...m, text: m.text + event.text }));
        if (event.type === "reset") update((m) => ({ ...m, text: "" }));
        if (event.type === "error") update((m) => ({ ...m, text: event.message ?? t("retry") }));
        if (event.type === "done" && event.result)
          update((m) => ({ ...m, citations: event.result!.citations, schemeIds: event.result!.scheme_ids ?? [] }));
      }, abort.current.signal);
    } catch {
      update((m) => ({ ...m, text: t("retry") }));
    } finally {
      setBusy(false);
    }
  }

  function listen() {
    if (listening) return recognition.current?.stop();
    const r = new Recognition();
    r.lang = getLanguageMeta(lang).locale;
    r.onresult = (e: { results: { transcript: string }[][] }) => setInput(e.results[0][0].transcript);
    r.onend = () => setListening(false);
    r.onerror = (e: { error: string }) => setNotice(`Voice input: ${e.error}`);
    recognition.current = r;
    setListening(true);
    r.start();
  }

  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_300px]">
      <section className="glass flex min-h-[65vh] flex-col p-4">
        <div className="flex-1 space-y-4" aria-live="polite">
          {messages.length === 0 && (
            <div className="grid gap-2 pt-10 text-center">
              {(["q1", "q2", "q3"] as const).map((key) => (
                <button key={key} className="btn-ghost text-sm" onClick={() => ask(t(key))}>{t(key)}</button>
              ))}
            </div>
          )}
          {messages.map((m, i) => (
            <motion.div key={i} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
              className={`max-w-[88%] rounded-2xl px-4 py-3 text-sm ${m.role === "user"
                  ? "ml-auto bg-saffron text-navy shadow-sm"
                  : "border border-slate-200 bg-slate-50 shadow-sm dark:border-transparent dark:bg-white/10"
                }`}>
              {m.text ? (
                m.role === "user" ? <p className="whitespace-pre-wrap">{m.text}</p> : <RichText text={m.text} />
              ) : busy && (
                <span className="flex gap-1 py-1" aria-label="Typing">
                  {[0, 1, 2].map((d) => (
                    <motion.i key={d} className="h-2 w-2 rounded-full bg-current" animate={{ opacity: [0.2, 1, 0.2] }}
                      transition={{ repeat: Infinity, duration: 1, delay: d * 0.2 }} />
                  ))}
                </span>
              )}
              {!!m.citations?.length && (
                <div className="mt-3 flex flex-wrap items-center gap-1.5 text-xs">
                  <b>{t("sources")}:</b>
                  {m.citations.map((c) => (
                    <span key={`${c.document}-${c.page}`} title={c.scheme} className="inline-flex items-center gap-1 rounded-full border border-current/25 bg-white px-2 py-0.5 dark:bg-transparent">
                      <FileText size={11} /> {c.document}, p. {c.page}{c.demo ? " · DEMO" : ""}
                    </span>
                  ))}
                </div>
              )}
              {!!m.schemeIds?.length && (
                <div className="mt-3 flex flex-wrap gap-2">
                  <Link className="btn-primary !py-1.5 text-xs" to={`/apply-flow?scheme=${encodeURIComponent(m.schemeIds[0])}`}>{t("applyBtn")}</Link>
                  <Link className="btn-ghost !py-1.5 text-xs" to="/schemes">{t("schemes")}</Link>
                  <Link className="btn-ghost !py-1.5 text-xs" to={`/documents?scheme=${encodeURIComponent(m.schemeIds[0])}`}>{t("checklist")}</Link>
                  <Link className="btn-ghost !py-1.5 text-xs" to={`/apply?scheme=${encodeURIComponent(m.schemeIds[0])}`}>{t("guide")}</Link>
                </div>
              )}
            </motion.div>
          ))}
          <div ref={end} />
        </div>
        {notice && <p role="alert" className="mt-2 text-sm text-amber-700 dark:text-amber-300">{notice}</p>}
        <form className="mt-4 flex gap-2" onSubmit={(e) => { e.preventDefault(); ask(input); }}>
          <input className="field" value={input} maxLength={1000} placeholder={t("ask")} aria-label={t("ask")}
            onChange={(e) => setInput(e.target.value)} />
          {Recognition && (
            <button type="button" className={listening ? "btn-primary !px-3" : "btn-ghost !px-3"} onClick={listen} aria-label={t("voice")} aria-pressed={listening}>
              <Mic size={18} />
            </button>
          )}
          <button className="btn-primary !px-3" disabled={busy || !input.trim()} aria-label={t("send")}><Send size={18} /></button>
          <button type="button" className="btn-ghost !px-3" disabled={busy || !messages.length} aria-label={t("clear")}
            onClick={() => { setMessages([]); setEvents([]); }}><Trash2 size={18} /></button>
        </form>
      </section>
      <aside><AgentGraph events={events} /></aside>
    </div>
  );
}