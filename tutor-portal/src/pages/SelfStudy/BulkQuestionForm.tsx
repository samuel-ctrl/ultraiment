import { Fragment, useState, useEffect, useRef } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { Check, Copy } from "lucide-react";
import { Toast, useToast, MathText, Button, ConfirmDialog } from "@shared";
import api from "../../api/client";
import {
  OPTION_LETTERS,
  QUESTION_PATTERN,
  QUESTION_PATTERN_WITH_VISUALS,
  buildQuestionPrompt,
  draftProblems,
  parseQuestions,
  slotLabel,
} from "../../utils/parseQuestions";
import type { QuestionDraft, VisualSlot } from "../../utils/parseQuestions";
import { buildVisualPrompt, checkDraftVisuals, visualPayload } from "../../utils/visuals";
import { VisualField } from "../../components/VisualField";
import { BulkActions, SelectQuestion, useSelection } from "../../components/BulkActions";

interface ReviewItem extends QuestionDraft {
  /** Position in the paste, from 1. Kept when other questions are saved or removed. */
  number: number;
  editing: boolean;
}

const inputClass =
  "w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary-500 focus:border-transparent";

/** Adds pasted questions to a topic, or to a quiz set when the route has a quizSetId. */
export default function BulkQuestionForm() {
  const { topicId, quizSetId } = useParams<{ topicId: string; quizSetId: string }>();
  const apiPath = quizSetId ? `/quiz-sets/${quizSetId}` : `/topics/${topicId}`;
  const backPath = quizSetId ? `/quiz-sets/${quizSetId}/questions` : `/self-study/topics/${topicId}/questions`;
  const navigate = useNavigate();
  const [title, setTitle] = useState("");
  const [count, setCount] = useState("5");
  const [withVisuals, setWithVisuals] = useState(true);
  const [checking, setChecking] = useState(false);
  const [copied, setCopied] = useState(false);
  const [pasted, setPasted] = useState("");
  const [parseError, setParseError] = useState("");
  const [items, setItems] = useState<ReviewItem[] | null>(null);
  const [timeLimit, setTimeLimit] = useState("60");
  const [saving, setSaving] = useState(false);
  const [savedCount, setSavedCount] = useState(0);
  const [foundCount, setFoundCount] = useState(0);
  const topRef = useRef<HTMLDivElement>(null);
  const { toast, showApiError, showError, dismiss } = useToast();

  useEffect(() => {
    api.get(apiPath)
      .then((res) => setTitle(quizSetId ? res.data.name : res.data.title))
      .catch((err) => showApiError(err, `Failed to load ${quizSetId ? "quiz set" : "topic"}.`));
  }, [apiPath]);

  const prompt = buildQuestionPrompt(title || "your topic", Number(count) || 5, withVisuals);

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
    setItems(drafts.map((d, i) => ({ ...d, number: i + 1, editing: draftProblems({ ...d, visualErrors: {} }).length > 0 })));
    setFoundCount(drafts.length);
    selection.clear();
    topRef.current?.scrollIntoView();
  };

  const update = (number: number, change: Partial<ReviewItem>) =>
    setItems((prev) => prev && prev.map((it) => (it.number === number ? { ...it, ...change } : it)));

  const ready = (items ?? []).filter((it) => draftProblems(it).length === 0);
  const broken = (items ?? []).filter((it) => draftProblems(it).length > 0);
  const asked = Number(count);
  const selection = useSelection((items ?? []).map((it) => it.number));
  const [confirmRemove, setConfirmRemove] = useState(false);
  const seconds = Number(timeLimit);
  const timeLimitValid = Number.isInteger(seconds) && seconds >= 10 && seconds <= 300;

  const save = async () => {
    if (ready.length === 0) return;
    setSaving(true);
    try {
      await api.post(`${apiPath}/questions/bulk`, {
        questions: ready.map((it) => ({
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
      if (broken.length === 0) {
        navigate(backPath);
        return;
      }
      setSavedCount((n) => n + ready.length);
      setItems(broken);
      topRef.current?.scrollIntoView();
    } catch (err) {
      showApiError(err, "Failed to create questions.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div ref={topRef} className="max-w-3xl mx-auto">
      {toast && <Toast message={toast.message} type={toast.type} onDismiss={dismiss} />}
      <button
        onClick={() => navigate(backPath)}
        className="text-sm text-gray-500 hover:text-gray-700 mb-4 inline-flex items-center gap-1"
      >
        &larr; Back to Questions
      </button>
      <h1 className="text-xl font-semibold text-gray-800 mb-6">
        Bulk Add Questions
        {title && (
          <span className="text-sm font-normal text-gray-500 ml-2">— {title}</span>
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
          {savedCount > 0 && (
            <p role="status" className="mb-4 p-4 rounded-lg border border-green-300 bg-green-50 text-sm font-medium text-green-800">
              {savedCount} question{savedCount !== 1 ? "s" : ""} added.{" "}
              {items.length > 0 && "Fix the ones below and add them too."}
            </p>
          )}
          {savedCount === 0 && asked > foundCount && (
            <p role="alert" className="mb-4 p-4 rounded-lg border border-amber-300 bg-amber-50 text-sm text-amber-800">
              <span className="font-semibold">Only {foundCount} of {asked} questions found.</span>{" "}
              If you expected {asked}, the AI's answer may have been cut off. Ask it for the missing ones and add them separately.
            </p>
          )}
          {broken.length > 0 && (
            <div role="alert" className="mb-4 p-4 rounded-lg border-2 border-red-300 bg-red-50 text-sm text-red-800">
              <p className="font-semibold">
                {broken.length} question{broken.length !== 1 ? "s" : ""} can't be added yet
              </p>
              <ul className="mt-2 space-y-2">
                {broken.map((it) => (
                  <li key={it.number}>
                    <button
                      type="button"
                      onClick={() => document.getElementById(`bulk-question-${it.number}`)?.scrollIntoView({ behavior: "smooth" })}
                      className="font-semibold underline"
                    >
                      Question {it.number}
                    </button>
                    {draftProblems(it).map((problem) => <span key={problem} className="block">{problem}</span>)}
                  </li>
                ))}
              </ul>
              {ready.length > 0 && (
                <p className="mt-3">
                  The other {ready.length} {ready.length !== 1 ? "are" : "is"} fine. You can add {ready.length !== 1 ? "them" : "it"} now and fix {broken.length !== 1 ? "these" : "this one"} after.
                </p>
              )}
            </div>
          )}
          <div className="flex flex-wrap items-end justify-between gap-3 mb-4">
            <div>
              <p className="text-sm font-medium text-gray-800">
                {items.length} question{items.length !== 1 ? "s" : ""} {savedCount > 0 ? "left" : "found"}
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

          {items.length > 0 && (
            <BulkActions
              selectedCount={selection.selected.length}
              allSelected={selection.allSelected}
              onToggleAll={selection.toggleAll}
              actions={[{ label: "Remove selected", variant: "danger", onClick: () => setConfirmRemove(true) }]}
              className="mb-3"
            />
          )}
          <ConfirmDialog
            open={confirmRemove}
            title={`Remove ${selection.selected.length} question${selection.selected.length !== 1 ? "s" : ""}`}
            message="They won't be added. Questions you have already added are not affected."
            confirmLabel="Remove"
            variant="danger"
            onConfirm={() => {
              setItems(items.filter((it) => !selection.isSelected(it.number)));
              selection.clear();
              setConfirmRemove(false);
            }}
            onCancel={() => setConfirmRemove(false)}
          />

          <div className="space-y-3">
            {items.map((item) => (
              <ReviewCard
                key={item.number}
                item={item}
                number={item.number}
                selected={selection.isSelected(item.number)}
                onToggleSelected={() => selection.toggle(item.number)}
                onChange={(change) => update(item.number, change)}
                onRemove={() => setItems(items.filter((it) => it.number !== item.number))}
              />
            ))}
          </div>

          <div className="sticky bottom-0 mt-4 p-4 bg-white border border-gray-200 rounded-lg flex flex-wrap items-center justify-between gap-3">
            {/* Once some are saved, reviewing the same text again would add them twice. */}
            <Button
              variant="outline"
              color="secondary"
              disabled={saving}
              onClick={() => (savedCount > 0 ? navigate(backPath) : setItems(null))}
            >
              {savedCount > 0 ? "Finish without the rest" : "Back to pasted text"}
            </Button>
            <div className="flex items-center gap-3">
              {broken.length > 0 && (
                <span className="text-sm font-medium text-red-700">
                  {broken.length} question{broken.length !== 1 ? "s need" : " needs"} fixing
                </span>
              )}
              <Button
                color="success"
                loading={saving}
                disabled={ready.length === 0 || !timeLimitValid}
                onClick={save}
              >
                Add {ready.length} question{ready.length !== 1 ? "s" : ""}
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
  selected: boolean;
  onToggleSelected: () => void;
  onChange: (change: Partial<ReviewItem>) => void;
  onRemove: () => void;
}

function ReviewCard({ item, number, selected, onToggleSelected, onChange, onRemove }: ReviewCardProps) {
  const problems = draftProblems(item);

  const visualField = (slot: VisualSlot, canAdd: boolean) => (
    <VisualField
      label={slotLabel(slot)}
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
    <div
      id={`bulk-question-${number}`}
      className={`bg-white rounded-lg p-4 scroll-mt-4 ${problems.length ? "border-2 border-red-300" : "border border-gray-200"}`}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-center gap-3 pt-1">
          <SelectQuestion number={number} checked={selected} onToggle={onToggleSelected} />
          <span className="text-xs text-gray-400 font-medium">#{number}</span>
        </div>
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

      {problems.length > 0 && (
        <ul className="mt-2 text-sm font-medium text-red-700">
          {problems.map((problem) => <li key={problem}>{problem}</li>)}
        </ul>
      )}
      {item.hasExtraOptions && (
        <p className="mt-2 text-sm text-amber-700">
          This question had more than 4 options. Only A to D are kept.
        </p>
      )}

      {visualField("question", true)}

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
          <Fragment key={letter}>{visualField(letter, item.editing)}</Fragment>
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
      {visualField("explanation", true)}
    </div>
  );
}
