import React, { useEffect, useMemo, useState } from 'react';
import { Award, CheckCircle, Clock, Lock, Upload, X, AlertCircle } from 'lucide-react';
import type { ChecklistAssignmentItem } from '@/services/api';
import { canSubmitChecklist, parseChecklistSteps } from '@/lib/checklistProgress';

interface ChecklistTaskCardProps {
  item: ChecklistAssignmentItem;
  onStart: (templateId: string) => Promise<void>;
  onSubmit: (templateId: string, completedSteps: string[]) => Promise<void>;
  isStarting?: boolean;
  isSubmitting?: boolean;
  readOnly?: boolean;
}

export function ChecklistTaskCard({
  item,
  onStart,
  onSubmit,
  isStarting = false,
  isSubmitting = false,
  readOnly = false,
}: ChecklistTaskCardProps) {
  const [showChecklistModal, setShowChecklistModal] = useState(false);
  const [checkedSteps, setCheckedSteps] = useState<Record<number, boolean>>({});
  const [submitError, setSubmitError] = useState<string | null>(null);

  const checklistSteps = useMemo(
    () => parseChecklistSteps(item.instructions),
    [item.instructions]
  );

  const status = item.assignment?.status || 'assigned';
  const isLocked = item.unlocked === false;
  const allStepsChecked = canSubmitChecklist(checklistSteps, checkedSteps);

  useEffect(() => {
    if (!showChecklistModal) {
      setCheckedSteps({});
      setSubmitError(null);
    }
  }, [showChecklistModal]);

  const handleStart = async () => {
    setSubmitError(null);
    try {
      await onStart(item.id);
    } catch (err: any) {
      setSubmitError(err?.message || 'Failed to start assignment.');
    }
  };

  const handleCompleteAssignment = async () => {
    if (!allStepsChecked || isSubmitting) return;
    setSubmitError(null);
    try {
      await onSubmit(item.id, checklistSteps);
      setShowChecklistModal(false);
    } catch (err: any) {
      // Keep dialog and checked steps intact on failure
      setSubmitError(err?.message || 'Failed to submit checklist. Please try again.');
    }
  };

  const renderStatusBadge = () => {
    if (isLocked) {
      return (
        <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[11px] font-semibold bg-slate-100 text-slate-600 border border-slate-200 shrink-0">
          <Lock size={12} /> Locked
        </span>
      );
    }
    if (status === 'verified') {
      return (
        <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[11px] font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200 shrink-0">
          <CheckCircle size={12} /> Completed
        </span>
      );
    }
    if (status === 'submitted') {
      return (
        <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[11px] font-semibold bg-sky-50 text-sky-700 border border-sky-200 shrink-0">
          <Clock size={12} /> Pending Approval
        </span>
      );
    }
    if (status === 'started') {
      return (
        <span className="inline-flex items-center px-2.5 py-1 rounded-full text-[11px] font-semibold bg-amber-100 text-amber-800 border border-amber-200 shrink-0">
          Started
        </span>
      );
    }
    if (status === 'rejected') {
      return (
        <span className="inline-flex items-center px-2.5 py-1 rounded-full text-[11px] font-semibold bg-rose-50 text-rose-700 border border-rose-200 shrink-0">
          Needs Resubmission
        </span>
      );
    }
    return (
      <span className="inline-flex items-center px-2.5 py-1 rounded-full text-[11px] font-semibold bg-slate-500 text-white shrink-0">
        Not Yet Started
      </span>
    );
  };

  return (
    <>
      <div className="bg-white border border-[#e2e8f0] rounded-2xl p-5 shadow-2xs space-y-4">
        {/* Header: Title + Status Badge */}
        <div className="flex items-start justify-between gap-3">
          <div className="space-y-1">
            <h3 className="text-base font-bold text-[#0f172a] leading-snug">
              {item.title}
            </h3>
            {item.description && (
              <p className="text-xs text-[#64748b] leading-relaxed">
                {item.description}
              </p>
            )}
          </div>
          {renderStatusBadge()}
        </div>

        {/* Metadata row: points, duration, difficulty, day, approval */}
        <div className="flex flex-wrap items-center gap-3 text-xs text-[#475569]">
          <span className="inline-flex items-center gap-1.5 font-medium">
            <Award size={14} className="text-amber-500" />
            {item.points_reward} points
          </span>
          <span className="inline-flex items-center gap-1.5 font-medium">
            <Clock size={14} className="text-sky-600" />
            {item.estimated_minutes} min
          </span>
          <span className="px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-[#f1f5f9] text-[#334155]">
            {item.difficulty}
          </span>
          {item.day_number && (
            <span className="px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200">
              Day {item.day_number}
            </span>
          )}
          <span className="px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-slate-50 text-slate-600 border border-slate-200">
            {item.require_approval ? 'Teacher Approval' : 'Auto Unlock'}
          </span>
        </div>

        {status === 'rejected' && item.assignment?.review_comments && (
          <div className="rounded-xl bg-rose-50 border border-rose-200 p-3 text-xs text-rose-800">
            <span className="font-bold">Teacher Feedback:</span> {item.assignment.review_comments}
          </div>
        )}

        {/* Instructions Box */}
        <div className="space-y-1.5">
          <div className="text-xs font-bold text-[#1e293b]">Instructions:</div>
          {checklistSteps.length > 0 ? (
            <div className="rounded-xl bg-[#f8fafc] border border-[#e2e8f0] p-3.5">
              <ul className="space-y-1.5 text-xs text-[#334155]">
                {checklistSteps.map((step, index) => (
                  <li key={index} className="flex items-start gap-2 leading-relaxed">
                    <span className="text-[#64748b] mt-0.5">•</span>
                    <span>{step}</span>
                  </li>
                ))}
              </ul>
            </div>
          ) : (
            <div className="rounded-xl bg-[#f8fafc] border border-[#e2e8f0] p-3 text-xs text-[#64748b]">
              No instructions available for this assignment.
            </div>
          )}
        </div>

        {submitError && !showChecklistModal && (
          <div className="rounded-lg bg-rose-50 border border-rose-200 p-2.5 text-xs text-rose-700 flex items-center gap-2">
            <AlertCircle size={14} className="shrink-0" />
            <span>{submitError}</span>
          </div>
        )}

        {/* Action Button / Status Footer */}
        {!readOnly && (
          <div className="pt-1">
            {isLocked ? (
              <div className="w-full p-3 bg-slate-50 border border-slate-200 rounded-xl flex items-center justify-center gap-2 text-xs font-semibold text-slate-600">
                <Lock size={14} className="text-slate-500 shrink-0" />
                <span>{item.lock_reason || 'Complete the previous task first to unlock this assignment.'}</span>
              </div>
            ) : (
            <>
            {status === 'assigned' && (
              <button
                type="button"
                onClick={handleStart}
                disabled={isStarting}
                className="w-full py-2.5 px-4 rounded-xl bg-[#0056d2] hover:bg-[#0044a8] disabled:opacity-60 text-white text-xs font-semibold flex items-center justify-center gap-2 transition cursor-pointer"
              >
                <Upload size={14} />
                {isStarting ? 'Starting...' : 'Start Assignment'}
              </button>
            )}

            {(status === 'started' || status === 'rejected') && (
              <button
                type="button"
                onClick={() => setShowChecklistModal(true)}
                className="w-full py-2.5 px-4 rounded-xl bg-[#0056d2] hover:bg-[#0044a8] text-white text-xs font-semibold flex items-center justify-center gap-2 transition cursor-pointer"
              >
                <Upload size={14} />
                {status === 'rejected' ? 'Resubmit Assignment' : 'Submit Assignment'}
              </button>
            )}

            {status === 'submitted' && (
              <div className="w-full p-3 bg-sky-50 border border-sky-200 rounded-xl text-center">
                <div className="flex items-center justify-center gap-2 text-sky-700 text-xs font-semibold">
                  <Clock size={15} />
                  <span>Submitted — Pending Teacher Approval</span>
                </div>
                <p className="text-[11px] text-sky-600 mt-0.5">
                  Your teacher will review and approve this checklist to unlock the next day.
                </p>
              </div>
            )}

            {status === 'verified' && (
              <div className="w-full p-3 bg-emerald-50 border border-emerald-200 rounded-xl text-center">
                <div className="flex items-center justify-center gap-2 text-emerald-700 text-xs font-semibold">
                  <CheckCircle size={15} />
                  <span>Completed</span>
                </div>
                <p className="text-[11px] text-emerald-600 mt-0.5">
                  This task has been marked as completed.
                </p>
              </div>
            )}
            </>
            )}
          </div>
        )}
      </div>

      {/* Checklist Submission Dialog (Matching Image 3) */}
      {showChecklistModal && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 backdrop-blur-[1px] p-4"
          role="dialog"
          aria-modal="true"
          aria-labelledby={`checklist-dialog-title-${item.id}`}
        >
          <div className="w-full max-w-lg rounded-2xl bg-white shadow-xl border border-[#e2e8f0] p-6 space-y-4">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h3
                  id={`checklist-dialog-title-${item.id}`}
                  className="text-base font-bold text-[#0f172a]"
                >
                  {item.title}
                </h3>
                <p className="text-xs text-[#64748b] mt-1">
                  Tick every step below once you have completed it.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setShowChecklistModal(false)}
                className="p-1.5 rounded-lg text-[#64748b] hover:bg-[#f1f5f9] hover:text-[#0f172a] transition"
                aria-label="Close dialog"
              >
                <X size={16} />
              </button>
            </div>

            {checklistSteps.length > 0 ? (
              <div className="space-y-2.5 max-h-[50vh] overflow-y-auto pr-1">
                {checklistSteps.map((step, index) => (
                  <label
                    key={index}
                    className="flex items-start gap-3 p-3.5 rounded-xl border border-[#e2e8f0] bg-[#f8fafc] hover:bg-[#f1f5f9]/70 cursor-pointer transition"
                  >
                    <input
                      type="checkbox"
                      checked={!!checkedSteps[index]}
                      onChange={(e) =>
                        setCheckedSteps((prev) => ({
                          ...prev,
                          [index]: e.target.checked,
                        }))
                      }
                      className="mt-0.5 h-4 w-4 rounded border-[#cbd5e1] text-[#0056d2] focus:ring-[#0056d2] cursor-pointer"
                    />
                    <span className="text-xs text-[#1e293b] leading-relaxed select-none">
                      {step}
                    </span>
                  </label>
                ))}
              </div>
            ) : (
              <div className="p-4 rounded-xl bg-[#f8fafc] border border-[#e2e8f0] text-xs text-[#64748b]">
                No instructions available for this assignment.
              </div>
            )}

            {submitError && (
              <div className="rounded-lg bg-rose-50 border border-rose-200 p-2.5 text-xs text-rose-700 flex items-center gap-2">
                <AlertCircle size={14} className="shrink-0" />
                <span>{submitError}</span>
              </div>
            )}

            {allStepsChecked && (
              <button
                type="button"
                onClick={handleCompleteAssignment}
                disabled={isSubmitting}
                className="w-full py-2.5 px-4 rounded-xl bg-emerald-600 hover:bg-emerald-700 disabled:opacity-60 text-white text-xs font-semibold flex items-center justify-center gap-2 transition cursor-pointer"
              >
                <CheckCircle size={15} />
                {isSubmitting ? 'Submitting...' : 'Completed'}
              </button>
            )}
          </div>
        </div>
      )}
    </>
  );
}
