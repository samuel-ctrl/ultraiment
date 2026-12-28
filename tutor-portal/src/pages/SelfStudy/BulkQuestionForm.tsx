import { Fragment, useState, useEffect } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { Check, Copy } from "lucide-react";
import { Toast, useToast, MathText, Button } from "@shared";
import api from "../../api/client";
import {
  OPTION_LETTERS,
  QUESTION_PATTERN,
  QUESTION_PATTERN_WITH_VISUALS,
  buildQuestionPrompt,
  draftProblems,
  parseQuestions,
} from "../../utils/parseQuestions";
import type { QuestionDraft, VisualSlot } from "../../utils/parseQuestions";
import { buildVisualPrompt, checkDraftVisuals, visualPayload } from "../../utils/visuals";
import { VisualField } from "../../components/VisualField";

interface ReviewItem extends QuestionDraft {
  key: number;
  editing: boolean;
}

const inputClass =
  "w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary-500 focus:border-transparent";

export default function BulkQuestionForm() {
  const { topicId } = useParams<{ topicId: string }>();
  const navigate = useNavigate();
  const [topicTitle, setTopicTitle] = useState("");
  const [count, setCount] = useState("5");
  const [withVisuals, setWithVisuals] = useState(true);
  const [checking, setChecking] = useState(false);
  const [copied, setCopied] = useState(false);
  const [pasted, setPasted] = useState("");
  const [parseError, setParseError] = useState("");
  const [items, setItems] = useState<ReviewItem[] | null>(null);
  const [timeLimit, setTimeLimit] = useState("60");
  const [saving, setSaving] = useState(false);
  const { toast, showApiError, showError, dismiss } = useToast();

  useEffect(() => {
    api.get(`/topics/${topicId}`)
      .then((res) => setTopicTitle(res.data.title))
      .catch((err) => showApiError(err, "Failed to load topic."));
  }, [topicId]);

  const backPath = `/self-study/topics/${topicId}/questions`;
  const prompt = buildQuestionPrompt(topicTitle || "your topic", Number(count) || 5, withVisuals);

  const copyPrompt = async () => {
    try {
      await navigator.clipboard.writeText(prompt);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      showError("Could not copy. Select the prompt text and copy it manually.");
    }
  };

  const review = async () => {
    const parsed = parseQuestions(pasted);
    if (parsed.length === 0) {
      setParseError('No questions found. Each question should start with "Q:" as in the pattern above.');
      return;
    }
    setParseError("");
    setChecking(true);
    let drafts: QuestionDraft[];
    try {
      drafts = await Promise.all(parsed.map(checkDraftVisuals));
    } catch {
      showError("Could not check the visuals. Check your connection and try again.");
      return;
    } finally {
      setChecking(false);
    }
    setItems(drafts.map((d, i) => ({ ...d, key: i, editing: draftProblems({ ...d, visualErrors: {} }).length > 0 })));
    window.scrollTo(0, 0);
  };

  const update = (key: number, change: Partial<ReviewItem>) =>
    setItems((prev) => prev && prev.map((it) => (it.key === key ? { ...it, ...change } : it)));

  const needFixing = (items ?? []).filter((it) => draftProblems(it).length > 0).length;
  const seconds = Number(timeLimit);
  const timeLimitValid = Number.isInteger(seconds) && seconds >= 10 && seconds <= 300;

  const save = async () => {
    if (!items) return;
    setSaving(true);
    try {
      await api.post(`/topics/${topicId}/questions/bulk`, {
        questions: items.map((it) => ({
          question_text: it.question.trim(),
          option_a: it.options.A.trim(),
          option_b: it.options.B.trim(),
          option_c: it.options.C.trim(),
          option_d: it.options.D.trim(),
          correct_option: it.correct,
          explanation: it.explanation.trim() || null,
          ...visualPayload(it.visuals),
          time_limit_seconds: seconds,
        })),
      });
      navigate(backPath);
    } catch (err) {
      showApiError(err, "Failed to create questions.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="max-w-3xl mx-auto">
      {toast && <Toast message={toast.message} type={toast.type} onDismiss={dismiss} />}
      <button
        onClick={() => navigate(backPath)}
        className="text-sm text-gray-500 hover:text-gray-700 mb-4 inline-flex items-center gap-1"
      >
        &larr; Back to Questions
      </button>
      <h1 className="text-xl font-semibold text-gray-800 mb-6">
        Bulk Add Questions
        {topicTitle && (
          <span className="text-sm font-normal text-gray-500 ml-2">— {topicTitle}</span>
        )}
      </h1>

      {!items ? (
        <div className="space-y-4">
          <section className="bg-white rounded-lg border border-gray-200 p-6">
            <h2 className="text-sm font-semibold text-gray-800">1. Copy this prompt into your AI tool</h2>
            <p className="text-sm text-gray-500 mt-1">
              Works with ChatGPT, Gemini, Claude and others. You can add your own notes or chapter text to it.
            </p>
            <div className="flex items-end justify-between gap-3 mt-4 mb-3">
              <label className="text-sm font-medium text-gray-700">
                Number of questions
                <input
                  type="number"
                  min={1}
                  value={count}
                  onChange={(e) => setCount(e.target.value)}
                  className={`${inputClass} mt-1`}
                />
              </label>
              <Button onClick={copyPrompt}>
                {copied ? <Check className="w-4 h-4" /> : <Copy className="w-4 h-4" />}
                {copied ? "Copied" : "Copy prompt"}
              </Button>
            </div>
            <label className="flex items-start gap-2 mb-3 text-sm text-gray-700">
              <input
                type="checkbox"
                checked={withVisuals}
                onChange={(e) => setWithVisuals(e.target.checked)}
                className="mt-0.5 w-4 h-4"
              />
              <span>
                Include animated visuals
                {withVisuals && Number(count) > 5 && (
                  <span className="block text-amber-700">
                    AI tools often cut off long answers. With visuals, ask for 5 questions at a time.
                  </span>
                )}
              </span>
            </label>
            <pre className="p-3 bg-gray-50 border border-gray-200 rounded-lg text-xs text-gray-700 whitespace-pre-wrap max-h-56 overflow-y-auto">
              {prompt}
            </pre>
          </section>

          <section className="bg-white rounded-lg border border-gray-200 p-6">
            <label htmlFor="bulk-paste" className="block text-sm font-semibold text-gray-800">
              2. Paste the AI's answer here
            </label>
            <textarea
              id="bulk-paste"
              value={pasted}
              onChange={(e) => { setPasted(e.target.value); setParseError(""); }}
              rows={16}
              placeholder={withVisuals ? QUESTION_PATTERN_WITH_VISUALS : QUESTION_PATTERN}
              className={`${inputClass} mt-3 font-mono`}
            />
            {parseError && <p role="alert" className="text-sm text-red-600 mt-2">{parseError}</p>}
            <div className="flex justify-end mt-4">
              <Button onClick={review} loading={checking} disabled={!pasted.trim()}>Review questions</Button>
            </div>
          </section>
        </div>
      ) : (
        <div>
          <div className="flex flex-wrap items-end justify-between gap-3 mb-4">
            <div>
              <p className="text-sm font-medium text-gray-800">
                {items.length} question{items.length !== 1 ? "s" : ""} found
              </p>
              <p className="text-sm text-gray-500">
                Check the correct answers. Click an option to change it.
              </p>
            </div>
            <label className="text-sm font-medium text-gray-700">
              Seconds per question
              <input
                type="number"
                min={10}
                max={300}
                value={timeLimit}
                onChange={(e) => setTimeLimit(e.target.value)}
                className={`${inputClass} mt-1`}
              />
              {!timeLimitValid && (
                <span className="block text-xs text-red-600 mt-1">Enter 10 to 300 seconds.</span>
              )}
            </label>
          </div>

          <div className="space-y-3">
            {items.map((item, idx) => (
              <ReviewCard
                key={item.key}
                item={item}
                number={idx + 1}
                onChange={(change) => update(item.key, change)}
                onRemove={() => setItems(items.filter((it) => it.key !== item.key))}
              />
            ))}
          </div>

          <div className="sticky bottom-0 mt-4 p-4 bg-white border border-gray-200 rounded-lg flex flex-wrap items-center justify-between gap-3">
            <Button variant="outline" color="secondary" disabled={saving} onClick={() => setItems(null)}>
              Back to pasted text
            </Button>
            <div className="flex items-center gap-3">
              {needFixing > 0 && (
                <span className="text-sm text-amber-700">
                  {needFixing} question{needFixing !== 1 ? "s need" : " needs"} fixing
                </span>
              )}
              <Button
                color="success"
                loading={saving}
                disabled={items.length === 0 || needFixing > 0 || !timeLimitValid}
                onClick={save}
              >
                Create {items.length} question{items.length !== 1 ? "s" : ""}
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function omit<T extends object>(obj: T, key: keyof T): T {
  const copy = { ...obj };
  delete copy[key];
  return copy;
}

interface ReviewCardProps {
  item: ReviewItem;
  number: number;
  onChange: (change: Partial<ReviewItem>) => void;
  onRemove: () => void;
}

function ReviewCard({ item, number, onChange, onRemove }: ReviewCardProps) {
  const problems = draftProblems(item);

  const visualField = (slot: VisualSlot, label: string, canAdd: boolean) => (
    <VisualField
      label={label}
      visual={item.visuals[slot]}
      error={item.visualErrors[slot]}
      prompt={buildVisualPrompt(slot, item)}
      canAdd={canAdd}
      className="mt-3"
      onChange={(visual) =>
        onChange({
          visuals: { ...item.visuals, [slot]: visual },
          visualErrors: omit(item.visualErrors, slot),
        })
      }
    />
  );

  return (
    <div className={`bg-white rounded-lg border p-4 ${problems.length ? "border-amber-300" : "border-gray-200"}`}>
      <div className="flex items-start justify-between gap-3">
        <span className="text-xs text-gray-400 font-medium pt-1">#{number}</span>
        <div className="flex-1 min-w-0 text-sm text-gray-800">
          {item.editing ? (
            <textarea
              aria-label={`Question ${number} text`}
              value={item.question}
              onChange={(e) => onChange({ question: e.target.value })}
              rows={3}
              className={inputClass}
            />
          ) : (
            <MathText text={item.question} className="whitespace-pre-wrap break-words" />
          )}
        </div>
        <div className="flex shrink-0">
          <Button variant="ghost" size="xs" onClick={() => onChange({ editing: !item.editing })}>
            {item.editing ? "Done" : "Edit"}
          </Button>
          <Button variant="ghost" color="danger" size="xs" onClick={onRemove}>Remove</Button>
        </div>
      </div>

      {problems.length > 0 && <p className="mt-2 text-sm text-amber-700">{problems.join(" ")}</p>}
      {item.hasExtraOptions && (
        <p className="mt-2 text-sm text-amber-700">
          This question had more than 4 options. Only A to D are kept.
        </p>
      )}

      {visualField("question", "Question visual", true)}

      <div className="grid sm:grid-cols-2 gap-2 mt-3">
        {OPTION_LETTERS.map((letter) => {
          const isCorrect = item.correct === letter;
          const colors = isCorrect
            ? "border-green-300 bg-green-50"
            : "border-gray-200 bg-gray-50 hover:bg-gray-100";
          const select = () => onChange({ correct: letter });
          return item.editing ? (
            <div key={letter} className="flex items-center gap-2">
              <button
                type="button"
                onClick={select}
                aria-pressed={isCorrect}
                aria-label={`Mark option ${letter} correct for question ${number}`}
                className={`w-9 h-9 shrink-0 rounded border text-sm font-medium ${colors}`}
              >
                {letter}
              </button>
              <input
                aria-label={`Question ${number} option ${letter}`}
                value={item.options[letter]}
                onChange={(e) => onChange({ options: { ...item.options, [letter]: e.target.value } })}
                className={inputClass}
              />
            </div>
          ) : (
            <button
              key={letter}
              type="button"
              onClick={select}
              aria-pressed={isCorrect}
              className={`p-2 rounded text-sm text-left border break-words min-w-0 ${colors}`}
            >
              <span className="font-medium text-gray-500 mr-1">{letter}.</span>
              <MathText text={item.options[letter]} />
            </button>
          );
        })}
      </div>

      <div className="grid sm:grid-cols-2 gap-x-4">
        {OPTION_LETTERS.map((letter) => (
          <Fragment key={letter}>{visualField(letter, `Option ${letter} visual`, item.editing)}</Fragment>
        ))}
      </div>

      {item.editing ? (
        <textarea
          aria-label={`Question ${number} explanation`}
          value={item.explanation}
          onChange={(e) => onChange({ explanation: e.target.value })}
          rows={2}
          placeholder="Explanation (optional)"
          className={`${inputClass} mt-2`}
        />
      ) : (
        item.explanation && (
          <div className="mt-3 p-2 bg-blue-50 rounded text-sm text-blue-800">
            <span className="font-medium">Explanation: </span>
            <MathText text={item.explanation} className="whitespace-pre-wrap" />
          </div>
        )
      )}
      {visualField("explanation", "Explanation visual", true)}
    </div>
  );
}
