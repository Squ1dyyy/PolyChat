import { useEffect, useState, type FormEvent } from "react";
import { api } from "./api";
import type { SettingsPublic, SettingsUpdate } from "./types";

// Поля ключей описаны декларативно — добавление нового провайдера = одна строка.
const KEY_FIELDS = [
  { field: "gemini_api_key", label: "Gemini API key" },
  { field: "groq_api_key", label: "Groq API key" },
] as const;

type KeyField = (typeof KEY_FIELDS)[number]["field"];

export default function SettingsModal({
  onClose,
  onSaved,
}: {
  onClose: () => void;
  // Вызывается после успешного сохранения — родитель перезагружает провайдеров.
  onSaved?: () => void;
}) {
  const [settings, setSettings] = useState<SettingsPublic | null>(null);
  const [drafts, setDrafts] = useState<Record<KeyField, string>>({
    gemini_api_key: "",
    groq_api_key: "",
  });
  // Какие ключи юзер пометил на удаление (нажал «очистить»).
  const [cleared, setCleared] = useState<Set<KeyField>>(new Set());
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedFlash, setSavedFlash] = useState(false);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const s = await api.getSettings();
        if (!cancelled) setSettings(s);
      } catch (e) {
        if (!cancelled) setError(e instanceof Error ? e.message : String(e));
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  // Esc закрывает модалку.
  useEffect(() => {
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  function hintFor(field: KeyField): string | null {
    if (!settings) return null;
    return field === "gemini_api_key"
      ? settings.gemini_api_key_hint
      : settings.groq_api_key_hint;
  }

  function isSet(field: KeyField): boolean {
    if (!settings) return false;
    return field === "gemini_api_key"
      ? settings.gemini_api_key_set
      : settings.groq_api_key_set;
  }

  async function save(e?: FormEvent) {
    e?.preventDefault();
    if (saving) return;
    // Отправляем только то, что юзер реально менял: введённые ключи и
    // помеченные на удаление (пустая строка на бэке стирает ключ).
    const payload: SettingsUpdate = {};
    for (const { field } of KEY_FIELDS) {
      const draft = drafts[field].trim();
      if (draft) payload[field] = draft;
      else if (cleared.has(field)) payload[field] = "";
    }
    if (Object.keys(payload).length === 0) {
      onClose();
      return;
    }

    setSaving(true);
    setError(null);
    try {
      const updated = await api.updateSettings(payload);
      setSettings(updated);
      setDrafts({ gemini_api_key: "", groq_api_key: "" });
      setCleared(new Set());
      setSavedFlash(true);
      setTimeout(() => setSavedFlash(false), 1500);
      onSaved?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div
      className="model-picker-overlay"
      role="dialog"
      aria-modal="true"
      aria-label="Настройки"
      onClick={onClose}
    >
      <div className="model-picker" onClick={(e) => e.stopPropagation()}>
        <header className="model-picker-header">
          <h3>Настройки</h3>
          <button
            type="button"
            className="model-picker-close"
            onClick={onClose}
            aria-label="Закрыть"
          >
            ✕
          </button>
        </header>

        <form className="settings-body" onSubmit={save}>
          {loading ? (
            <div className="muted">Загрузка…</div>
          ) : (
            <>
              <p className="settings-note muted">
                Свои API-ключи: каждый запрос к нейросети пойдёт с вашим
                ключом вместо общего серверного.
              </p>
              {KEY_FIELDS.map(({ field, label }) => {
                const markedClear = cleared.has(field);
                return (
                  <label className="settings-field" key={field}>
                    <span className="settings-field-label">{label}</span>
                    <div className="settings-field-row">
                      <input
                        type="password"
                        autoComplete="off"
                        value={drafts[field]}
                        placeholder={
                          markedClear
                            ? "будет удалён при сохранении"
                            : isSet(field)
                              ? `сохранён: ${hintFor(field) ?? "••••"}`
                              : "не задан — используется серверный"
                        }
                        onChange={(e) => {
                          const v = e.target.value;
                          setDrafts((prev) => ({ ...prev, [field]: v }));
                          // Ввод нового значения отменяет пометку «удалить».
                          if (v)
                            setCleared((prev) => {
                              const next = new Set(prev);
                              next.delete(field);
                              return next;
                            });
                        }}
                        maxLength={512}
                      />
                      {isSet(field) && !markedClear && (
                        <button
                          type="button"
                          className="ghost-btn"
                          title="Удалить сохранённый ключ"
                          onClick={() =>
                            setCleared((prev) => new Set(prev).add(field))
                          }
                        >
                          🗑
                        </button>
                      )}
                      {markedClear && (
                        <button
                          type="button"
                          className="ghost-btn"
                          title="Не удалять"
                          onClick={() =>
                            setCleared((prev) => {
                              const next = new Set(prev);
                              next.delete(field);
                              return next;
                            })
                          }
                        >
                          ↩
                        </button>
                      )}
                    </div>
                  </label>
                );
              })}

              {error && <div className="settings-error">{error}</div>}

              <div className="settings-actions">
                {savedFlash && <span className="settings-saved">✓ Сохранено</span>}
                <button type="button" className="ghost-btn" onClick={onClose}>
                  Закрыть
                </button>
                <button type="submit" className="primary-btn" disabled={saving}>
                  {saving ? "Сохраняю…" : "Сохранить"}
                </button>
              </div>
            </>
          )}
        </form>
      </div>
    </div>
  );
}
