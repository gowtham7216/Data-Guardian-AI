import React, { useState, useRef, useEffect, useContext } from "react";
import { AnimatePresence, motion as Motion } from "framer-motion";
import { MessageSquare, Send, X, Bot, User } from "lucide-react";
import axios from "axios";
import { DataContext } from "../context/contexts";
import { MotionButton, TypingDots } from "./MotionPrimitives";

const API_BASE_URL = "http://localhost:8000";

const QUICK_PROMPTS = [
  "How many rows?",
  "Any duplicates?",
  "List columns",
];

const ChatBot = () => {
  const [isOpen, setIsOpen] = useState(false);
  const [messages, setMessages] = useState([
    {
      role: "bot",
      text: "Hi! Upload a dataset and ask me about row counts, columns, duplicates, or quality anomalies.",
    },
  ]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);

  const { analysisData } = useContext(DataContext);
  const scrollRef = useRef(null);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages, isOpen, sending]);

  const submitQuestion = async (questionText) => {
    const question = questionText.trim();
    if (!question || sending) return;

    setMessages((prev) => [...prev, { role: "user", text: question }]);
    setInput("");
    setSending(true);

    if (!analysisData) {
      setMessages((prev) => [
        ...prev,
        {
          role: "bot",
          text: "Please upload and analyze a dataset first, then I can inspect it for you.",
        },
      ]);
      setSending(false);
      return;
    }

    try {
      const response = await axios.post(`${API_BASE_URL}/chat`, { question });
      setMessages((prev) => [
        ...prev,
        {
          role: "bot",
          text: response.data.answer || "I couldn't generate an answer. Please try again.",
        },
      ]);
    } catch (error) {
      if (import.meta.env.DEV) {
        console.error("Chat error:", error);
      }
      let errorMessage = "Sorry, I encountered an error. Please try again.";
      if (error.response?.data?.answer) {
        errorMessage = error.response.data.answer;
      } else if (error.response?.data?.error) {
        errorMessage = error.response.data.error;
      } else if (error.message) {
        errorMessage = error.message;
      }
      setMessages((prev) => [...prev, { role: "bot", text: errorMessage }]);
    } finally {
      setSending(false);
    }
  };

  const handleFormSubmit = (e) => {
    e.preventDefault();
    submitQuestion(input);
  };

  return (
    <div className="fixed bottom-5 right-5 z-50 flex flex-col items-end">
      <AnimatePresence>
        {isOpen && (
          <Motion.div
            initial={{ opacity: 0, y: 18, scale: 0.94 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 14, scale: 0.95 }}
            transition={{ type: "spring", stiffness: 420, damping: 30 }}
            className="origin-bottom-right w-[360px] sm:w-[390px] h-[480px] mb-3 ui-card rounded-2xl shadow-2xl flex flex-col overflow-hidden"
          >
            {/* Header */}
            <div className="px-4 py-3.5 bg-indigo-600 text-white flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Bot size={18} />
                <span className="text-sm font-bold">Data Guardian Assistant</span>
              </div>
              <button
                type="button"
                aria-label="Close chat assistant"
                onClick={() => setIsOpen(false)}
                className="p-1 rounded-lg hover:bg-white/15 transition-colors cursor-pointer"
              >
                <X size={16} />
              </button>
            </div>

            {/* Messages */}
            <div
              ref={scrollRef}
              className="flex-1 p-4 overflow-y-auto custom-scrollbar space-y-3"
            >
              {messages.map((msg, idx) => (
                <Motion.div
                  key={idx}
                  initial={{ opacity: 0, y: 6 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ duration: 0.18 }}
                  className={`flex items-start gap-2 ${
                    msg.role === "user" ? "flex-row-reverse" : "flex-row"
                  }`}
                >
                  <div
                    className={`w-7 h-7 rounded-full flex items-center justify-center shrink-0 ${
                      msg.role === "user"
                        ? "bg-indigo-600 text-white"
                        : "ui-subtle ui-text-secondary"
                    }`}
                  >
                    {msg.role === "user" ? <User size={13} /> : <Bot size={13} />}
                  </div>
                  <div
                    className={`max-w-[78%] rounded-2xl px-3.5 py-2.5 text-xs leading-relaxed ${
                      msg.role === "user"
                        ? "bg-indigo-600 text-white rounded-tr-xs"
                        : "ui-subtle ui-text rounded-tl-xs"
                    }`}
                  >
                    {msg.text}
                  </div>
                </Motion.div>
              ))}
              {sending && (
                <Motion.div
                  initial={{ opacity: 0, y: 4 }}
                  animate={{ opacity: 1, y: 0 }}
                  className="flex items-center gap-2 pl-9"
                >
                  <div className="ui-subtle rounded-2xl rounded-tl-xs px-3.5 py-2.5 inline-flex items-center gap-2 text-xs ui-text-muted">
                    <TypingDots />
                    <span>Gemini is thinking</span>
                  </div>
                </Motion.div>
              )}
            </div>

            {/* Quick Prompt Chips */}
            {analysisData && (
              <div className="px-3 py-2 border-t ui-border flex flex-wrap gap-1.5">
                {QUICK_PROMPTS.map((q) => (
                  <MotionButton
                    key={q}
                    disabled={sending}
                    onClick={() => submitQuestion(q)}
                    className="text-[11px] font-medium px-2.5 py-1 rounded-full ui-subtle hover:border-indigo-400 ui-text-secondary cursor-pointer transition-colors"
                  >
                    {q}
                  </MotionButton>
                ))}
              </div>
            )}

            {/* Input */}
            <form
              onSubmit={handleFormSubmit}
              className="p-3 border-t ui-border flex items-center gap-2"
            >
              <input
                type="text"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder="Ask about your dataset..."
                disabled={sending}
                className="flex-1 px-3.5 py-2 rounded-xl ui-input text-xs"
              />
              <MotionButton
                type="submit"
                disabled={sending || !input.trim()}
                aria-label="Send message"
                className="p-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-700 disabled:opacity-45 text-white transition-colors cursor-pointer"
              >
                <Send size={15} />
              </MotionButton>
            </form>
          </Motion.div>
        )}
      </AnimatePresence>

      <Motion.button
        type="button"
        aria-label={isOpen ? "Close AI assistant" : "Open AI assistant"}
        whileHover={{ scale: 1.06, y: -1 }}
        whileTap={{ scale: 0.94 }}
        transition={{ type: "spring", stiffness: 450, damping: 25 }}
        onClick={() => setIsOpen((prev) => !prev)}
        className="relative w-12 h-12 rounded-full bg-indigo-600 hover:bg-indigo-700 text-white shadow-lg flex items-center justify-center cursor-pointer"
      >
        <AnimatePresence mode="wait" initial={false}>
          <Motion.span
            key={isOpen ? "close" : "open"}
            initial={{ rotate: -45, opacity: 0, scale: 0.8 }}
            animate={{ rotate: 0, opacity: 1, scale: 1 }}
            exit={{ rotate: 45, opacity: 0, scale: 0.8 }}
            transition={{ duration: 0.14 }}
            className="flex items-center justify-center"
          >
            {isOpen ? <X size={20} /> : <MessageSquare size={20} />}
          </Motion.span>
        </AnimatePresence>
        {!isOpen && analysisData && (
          <span
            aria-hidden="true"
            className="absolute top-0.5 right-0.5 w-3 h-3 rounded-full bg-emerald-400 border-2 border-indigo-600"
          />
        )}
      </Motion.button>
    </div>
  );
};

export default ChatBot;
