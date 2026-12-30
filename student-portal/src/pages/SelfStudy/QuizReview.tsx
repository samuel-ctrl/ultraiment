import { MathText, MediaImage, VisualFrame } from "@shared";
import type { ReviewQuestion } from "@shared";

/** Every question with the student's answer, the correct one and the explanation. */
export default function QuizReview({ review }: { review: ReviewQuestion[] }) {
  return (
    <div>
      <h3 className="text-lg font-semibold text-gray-800 dark:text-gray-100 mb-4">Review Answers</h3>
      <div className="space-y-4">
        {review.map((q, idx) => {
          const options = [
            { key: "A", text: q.option_a, imageUrl: q.option_a_image_url, visual: q.option_visuals?.A },
            { key: "B", text: q.option_b, imageUrl: q.option_b_image_url, visual: q.option_visuals?.B },
            { key: "C", text: q.option_c, imageUrl: q.option_c_image_url, visual: q.option_visuals?.C },
            { key: "D", text: q.option_d, imageUrl: q.option_d_image_url, visual: q.option_visuals?.D },
          ];

          return (
            <div
              key={q.id}
              className={`bg-white dark:bg-gray-800 rounded-lg border-2 p-5 ${
                q.is_correct ? "border-green-200" : q.selected_option ? "border-red-200" : "border-gray-200 dark:border-gray-700"
              }`}
            >
              {/* Status badge */}
              <div className="flex items-center justify-between mb-3">
                <span className="text-sm font-medium text-gray-500 dark:text-gray-400">
                  Question {idx + 1}
                </span>
                <span
                  className={`px-2 py-0.5 rounded-full text-xs font-medium ${
                    q.is_correct
                      ? "bg-green-100 text-green-700"
                      : q.selected_option
                      ? "bg-red-100 text-red-700"
                      : "bg-gray-100 dark:bg-gray-700 text-gray-500 dark:text-gray-400"
                  }`}
                >
                  {q.is_correct ? "Correct" : q.selected_option ? "Incorrect" : "Not answered"}
                </span>
              </div>

              {/* Question text */}
              <p className="text-gray-800 dark:text-gray-100 mb-3 leading-relaxed">
                <MathText text={q.question_text} />
              </p>
              {q.question_image_url && (
                <MediaImage src={q.question_image_url} size={1600} alt="Question visual" className="mb-3 max-w-full h-auto rounded" />
              )}
              {q.question_visual && (
                <VisualFrame visual={q.question_visual} title={`Question ${idx + 1} visual`} expandable className="mb-3" />
              )}

              {/* Options */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                {options.map(({ key, text, imageUrl, visual }) => {
                  const isCorrect = key === q.correct_option;
                  const isSelected = key === q.selected_option;
                  const isWrong = isSelected && !isCorrect;

                  let optClass = "border-gray-200 dark:border-gray-700 bg-gray-50 dark:bg-gray-900 text-gray-600 dark:text-gray-300";
                  if (isCorrect) {
                    optClass = "border-green-400 bg-green-50 text-green-800";
                  } else if (isWrong) {
                    optClass = "border-red-400 bg-red-50 text-red-800 line-through";
                  }

                  return (
                    <div
                      key={key}
                      className={`p-2.5 rounded-lg border text-sm ${optClass}`}
                    >
                      <div className="flex items-center gap-2">
                        <span
                          className={`w-6 h-6 rounded-full flex items-center justify-center text-xs font-bold shrink-0 ${
                            isCorrect
                              ? "bg-green-500 text-white"
                              : isWrong
                              ? "bg-red-500 text-white"
                              : "bg-gray-200 dark:bg-gray-600 text-gray-500 dark:text-gray-400"
                          }`}
                        >
                          {isCorrect ? "✓" : isWrong ? "✗" : key}
                        </span>
                        <MathText text={text} />
                      </div>
                      {imageUrl && (
                        <MediaImage src={imageUrl} size={800} alt={`Option ${key}`} className="mt-2 max-w-full h-auto rounded" />
                      )}
                      {visual && (
                        <VisualFrame visual={visual} title={`Option ${key} visual`} passive maxHeight={260} className="mt-2" />
                      )}
                    </div>
                  );
                })}
              </div>

              {/* Explanation */}
              {(q.explanation || q.explanation_visual) && (
                <div className="mt-3 p-3 bg-blue-50 dark:bg-blue-900/20 rounded-lg border border-blue-200 dark:border-blue-800 text-sm text-blue-800 dark:text-blue-200">
                  <p className="font-medium">Explanation</p>
                  {q.explanation_visual && (
                    <VisualFrame visual={q.explanation_visual} title={`Question ${idx + 1} explanation visual`} expandable className="mt-2" />
                  )}
                  {q.explanation && (
                    <p className="mt-2 leading-relaxed"><MathText text={q.explanation} /></p>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
