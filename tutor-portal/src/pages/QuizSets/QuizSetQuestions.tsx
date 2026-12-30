import { useState, useEffect, useCallback } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { AlertTriangle, HelpCircle } from "lucide-react";
import {
  LoadingSpinner,
  EmptyState,
  ConfirmDialog,
  Toast,
  useToast,
  MathText,
  extractErrorMessage,
  Button,
  MediaImage, VisualFrame,
} from "@shared";
import type { Question } from "@shared";
import api from "../../api/client";
import { BulkActions, SelectQuestion, useSelection } from "../../components/BulkActions";

interface QuizSetInfo {
  id: string;
  name: string;
}

export default function QuizSetQuestions() {
  const { id: quizSetId } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const [quizSet, setQuizSet] = useState<QuizSetInfo | null>(null);
  const [questions, setQuestions] = useState<Question[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<Question | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [confirmBulkDelete, setConfirmBulkDelete] = useState(false);
  const [bulkDeleting, setBulkDeleting] = useState(false);
  const selection = useSelection(questions.map((q) => q.id));
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const { toast, showApiError, showSuccess, dismiss } = useToast();

  const fetchData = useCallback(async () => {
    setError(null);
    try {
      const [quizSetRes, questionsRes] = await Promise.all([
        api.get(`/quiz-sets/${quizSetId}`),
        api.get(`/quiz-sets/${quizSetId}/questions`, {
          params: { page: 1, page_size: 100, sort_by: "created_at", sort_order: "asc" },
        }),
      ]);
      setQuizSet(quizSetRes.data);
      setQuestions(questionsRes.data.items);
    } catch (err: unknown) {
      const status = (err as { response?: { status?: number } })?.response?.status;
      if (status === 404) {
        navigate("/quiz-sets");
      } else {
        setError(extractErrorMessage(err, "Failed to load questions."));
      }
    } finally {
      setLoading(false);
    }
  }, [quizSetId, navigate]);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  const handleDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      await api.delete(`/questions/${deleteTarget.id}`);
      showSuccess("Question deleted successfully.");
      setDeleteTarget(null);
      fetchData();
    } catch (err) {
      showApiError(err, "Failed to delete question.");
    } finally {
      setDeleting(false);
    }
  };

  const handleBulkDelete = async () => {
    setBulkDeleting(true);
    try {
      const { data } = await api.post("/questions/bulk-delete", { question_ids: selection.selected });
      showSuccess(`${data.deleted} question${data.deleted !== 1 ? "s" : ""} deleted.`);
      selection.clear();
      fetchData();
    } catch (err) {
      showApiError(err, "Failed to delete the questions.");
    } finally {
      setBulkDeleting(false);
      setConfirmBulkDelete(false);
    }
  };

  if (loading) return <LoadingSpinner fullPage />;
  if (error) {
    return (
      <EmptyState
        icon={<AlertTriangle className="w-6 h-6" />}
        variant="error"
        title="Something went wrong"
        description={error}
        action={{ label: "Try Again", onClick: () => { setLoading(true); fetchData(); } }}
      />
    );
  }
  if (!quizSet) return null;

  return (
    <div>
      {toast && <Toast message={toast.message} type={toast.type} onDismiss={dismiss} />}
      <div className="flex items-center justify-between mb-6">
        <div>
          <button
            onClick={() => navigate("/quiz-sets")}
            className="text-sm text-gray-500 hover:text-gray-700 mb-1 inline-flex items-center gap-1"
          >
            &larr; Back to Quiz Sets
          </button>
          <h1 className="text-xl font-semibold text-gray-800">
            {quizSet.name} — Questions
          </h1>
          <p className="text-sm text-gray-500 mt-0.5">
            {questions.length} question{questions.length !== 1 ? "s" : ""}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button color="secondary" onClick={() => navigate(`/quiz-sets/${quizSetId}/edit`)}>
            ✏️ Edit Quiz Set
          </Button>
          <Button color="secondary" onClick={() => navigate(`/quiz-sets/${quizSetId}/assign`)}>
            👥 Manage Assignments
          </Button>
          <Button color="success" onClick={() => navigate(`/quiz-sets/${quizSetId}/questions/new`)}>
            + Add Question
          </Button>
          <Button onClick={() => navigate(`/quiz-sets/${quizSetId}/questions/bulk`)}>
            Bulk Add
          </Button>
        </div>
      </div>

      {questions.length === 0 ? (
        <EmptyState
          icon={<HelpCircle className="w-6 h-6" />}
          title="No questions yet"
          description="Add quiz questions for this quiz set."
          action={{
            label: "Add Question",
            onClick: () => navigate(`/quiz-sets/${quizSetId}/questions/new`),
          }}
        />
      ) : (
        <div className="space-y-3">
          <BulkActions
            selectedCount={selection.selected.length}
            allSelected={selection.allSelected}
            onToggleAll={selection.toggleAll}
            actions={[{ label: "Delete selected", variant: "danger", onClick: () => setConfirmBulkDelete(true) }]}
          />
          {questions.map((q, idx) => (
            <div
              key={q.id}
              className="bg-white rounded-lg border border-gray-200 overflow-hidden"
            >
              <div
                className="flex items-center justify-between p-4 cursor-pointer hover:bg-gray-50"
                onClick={() => setExpandedId(expandedId === q.id ? null : q.id)}
              >
                <div className="flex items-center gap-3 flex-1 min-w-0">
                  <SelectQuestion
                    number={idx + 1}
                    checked={selection.isSelected(q.id)}
                    onToggle={() => selection.toggle(q.id)}
                  />
                  <span className="text-xs text-gray-400 font-medium w-6 shrink-0">
                    #{idx + 1}
                  </span>
                  <span className="text-sm text-gray-800 truncate">
                    <MathText text={q.question_text} />
                  </span>
                </div>
                <div className="flex items-center gap-2 shrink-0 ml-3">
                  <span className="px-2 py-0.5 bg-green-50 text-green-700 text-xs rounded font-medium">
                    {q.correct_option}
                  </span>
                  <span className="text-xs text-gray-400">{q.time_limit_seconds}s</span>
                  <Button
                    variant="ghost" color="primary" size="xs"
                    onClick={(e) => {
                      e.stopPropagation();
                      navigate(`/self-study/questions/${q.id}/edit`);
                    }}
                  >
                    Edit
                  </Button>
                  <Button
                    variant="ghost" color="danger" size="xs"
                    onClick={(e) => {
                      e.stopPropagation();
                      setDeleteTarget(q);
                    }}
                  >
                    Delete
                  </Button>
                </div>
              </div>

              {expandedId === q.id && (
                <div className="px-4 pb-4 pt-0 border-t border-gray-100">
                  {q.question_image_url && (
                    <MediaImage
                      src={q.question_image_url}
                      size={1200}
                      alt="Question visual"
                      className="mt-3 max-w-full max-h-64 h-auto rounded border border-gray-200"
                    />
                  )}
                  {q.question_visual && (
                    <VisualFrame visual={q.question_visual} title="Question visual" maxHeight={320} className="mt-3 max-w-lg" />
                  )}
                  <div className="grid grid-cols-2 gap-2 mt-3">
                    {(["A", "B", "C", "D"] as const).map((opt) => {
                      const key = `option_${opt.toLowerCase()}` as keyof Question;
                      const imgKey = `option_${opt.toLowerCase()}_image_url` as keyof Question;
                      const imgUrl = q[imgKey] as string | undefined;
                      const isCorrect = q.correct_option === opt;
                      return (
                        <div
                          key={opt}
                          className={`p-2 rounded text-sm border ${
                            isCorrect
                              ? "border-green-300 bg-green-50"
                              : "border-gray-200 bg-gray-50"
                          }`}
                        >
                          <span className="font-medium text-gray-500 mr-1">{opt}.</span>
                          <MathText text={String(q[key] ?? "")} />
                          {imgUrl && (
                            <MediaImage
                              src={imgUrl}
                              size={600}
                              alt={`Option ${opt}`}
                              className="mt-2 max-w-full max-h-40 h-auto rounded"
                            />
                          )}
                          {q.option_visuals?.[opt] && (
                            <VisualFrame visual={q.option_visuals[opt]!} title={`Option ${opt} visual`} passive maxHeight={200} className="mt-2" />
                          )}
                        </div>
                      );
                    })}
                  </div>
                  {q.explanation && (
                    <div className="mt-3 p-2 bg-blue-50 rounded text-sm text-blue-800">
                      <span className="font-medium">Explanation: </span>
                      <MathText text={q.explanation} />
                    </div>
                  )}
                  {q.explanation_visual && (
                    <VisualFrame visual={q.explanation_visual} title="Explanation visual" maxHeight={320} className="mt-3 max-w-lg" />
                  )}
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      <ConfirmDialog
        open={confirmBulkDelete}
        title={`Delete ${selection.selected.length} question${selection.selected.length !== 1 ? "s" : ""}`}
        alertMessage="This action cannot be undone."
        message="Students' answers to these questions will be deleted too."
        confirmLabel="Delete"
        variant="danger"
        countdownSeconds={5}
        onConfirm={handleBulkDelete}
        onCancel={() => setConfirmBulkDelete(false)}
        loading={bulkDeleting}
      />
      <ConfirmDialog
        open={!!deleteTarget}
        title="Delete Question"
        alertMessage="This action cannot be undone."
        message="Are you sure you want to delete this question?"
        confirmLabel="Delete"
        variant="danger"
        countdownSeconds={5}
        onConfirm={handleDelete}
        onCancel={() => setDeleteTarget(null)}
        loading={deleting}
      />
    </div>
  );
}
