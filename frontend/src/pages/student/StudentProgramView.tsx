import React, { useState, useEffect } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useParams } from 'wouter';
import {
  ArrowLeft, Check, Lock, Play, Layers, Clock, AlertCircle, Sparkles,
  ShieldCheck, Video, ListOrdered, ClipboardCheck, Info, ExternalLink,
  UserCheck, Award, Eye, CheckSquare
} from 'lucide-react';
import { studentApi, authApi, checklistAssignmentsApi } from '@/services/api';
import { PageTitle, StatusBadge, EmptyState, LoadingState, ErrorState } from '@/components/common/UIComponents';
import { ChecklistTaskCard } from '@/components/checklist/ChecklistTaskCard';
import { ProfileProgressOverview } from '@/components/checklist/ProfileProgressOverview';
import { categoryMatches } from '@/lib/checklistProgress';

function formatRemainingTime(seconds: number): string {
  if (seconds <= 0) return 'Unlocking now';
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  if (hours > 0) {
    return `${hours}h ${minutes}m`;
  }
  return `${minutes}m`;
}

export function StudentProgramView() {
  const { id = '' } = useParams<{ id: string }>();

  // URL search params for student_id
  const searchParams = new URLSearchParams(window.location.search);
  const urlStudentId = searchParams.get('student_id');

  const queryClient = useQueryClient();
  const [selectedStudentId, setSelectedStudentId] = useState<string | undefined>(urlStudentId || undefined);
  const [selectedTrackId, setSelectedTrackId] = useState<string>('ALL');
  const [selectedChecklistCategory, setSelectedChecklistCategory] = useState<string | null>(null);
  const [startingChecklistId, setStartingChecklistId] = useState<string | null>(null);
  const [submittingChecklistId, setSubmittingChecklistId] = useState<string | null>(null);

  const { data: user } = useQuery({
    queryKey: ['current_user'],
    queryFn: authApi.me
  });

  const isFacultyOrAdmin = user && (user.role === 'employee' || user.role === 'admin');

  // If faculty or admin, fetch assigned students for this program
  const { data: assignedStudents = [] } = useQuery({
    queryKey: ['assigned_students_for_program', id],
    queryFn: () => studentApi.getAssignedStudents(id),
    enabled: !!id && isFacultyOrAdmin
  });

  // Default to first assigned student if none selected
  useEffect(() => {
    if (isFacultyOrAdmin && assignedStudents.length > 0 && !selectedStudentId) {
      setSelectedStudentId(assignedStudents[0].student_id);
    }
  }, [isFacultyOrAdmin, assignedStudents, selectedStudentId]);

  const { data: tracks = [], isLoading, isError, error, refetch } = useQuery({
    queryKey: ['student_program_progress', id, selectedStudentId],
    queryFn: () => studentApi.getProgramProgress(id, selectedStudentId),
    enabled: !!id
  });

  const { data: checklistAssignments = [] } = useQuery({
    queryKey: ['program_checklist_assignments', id, selectedStudentId],
    queryFn: () => checklistAssignmentsApi.listForProgram(id, selectedStudentId),
    enabled: !!id
  });

  const invalidateChecklistQueries = () => {
    queryClient.invalidateQueries({ queryKey: ['program_checklist_assignments', id] });
    queryClient.invalidateQueries({ queryKey: ['student_checklist_assignments'] });
    queryClient.invalidateQueries({ queryKey: ['reward_wallet'] });
  };

  const startChecklistMutation = useMutation({
    mutationFn: (templateId: string) => checklistAssignmentsApi.start(templateId),
    onSuccess: () => invalidateChecklistQueries(),
  });

  const submitChecklistMutation = useMutation({
    mutationFn: ({ templateId, steps }: { templateId: string; steps: string[] }) =>
      checklistAssignmentsApi.submit(templateId, steps),
    onSuccess: () => invalidateChecklistQueries(),
  });

  const handleStartChecklist = async (templateId: string) => {
    setStartingChecklistId(templateId);
    try {
      await startChecklistMutation.mutateAsync(templateId);
    } finally {
      setStartingChecklistId(null);
    }
  };

  const handleSubmitChecklist = async (templateId: string, steps: string[]) => {
    setSubmittingChecklistId(templateId);
    try {
      await submitChecklistMutation.mutateAsync({ templateId, steps });
    } finally {
      setSubmittingChecklistId(null);
    }
  };

  if (isLoading) return <LoadingState label="Loading learning tracks and day progression" />;
  if (isError) return <ErrorState error={(error as Error)?.message} retry={() => refetch()} />;

  const displayedTracks = tracks.filter((t: any) => {
    if (selectedTrackId && selectedTrackId !== 'ALL') {
      return (t.trackId === selectedTrackId || t.id === selectedTrackId);
    }
    return true;
  });

  const currentStudent = assignedStudents.find((s: any) => s.student_id === selectedStudentId);
  const showTracksSection = Boolean(isFacultyOrAdmin || checklistAssignments.length === 0);

  return (
    <div className="space-y-6 max-w-5xl mx-auto pb-12">
      <div className="mb-2">
        <Link
          href={isFacultyOrAdmin ? "/daily-classes" : "/my-programs"}
          className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#6e7e76] hover:text-[#235341]"
        >
          <ArrowLeft size={14} /> Back to {isFacultyOrAdmin ? 'Assigned Programs' : 'My Programs'}
        </Link>
      </div>

      {/* FACULTY STUDENT SELECTOR BAR */}
      {isFacultyOrAdmin && (
        <div className="panel p-4 bg-[#f4faf6] border border-[#bce0cb] rounded-2xl flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-2.5">
            <UserCheck size={18} className="text-[#255f46]" />
            <div>
              <div className="text-xs font-bold text-[#1f4e39]">
                Review Assigned Student's Curriculum & Submissions
              </div>
              <div className="text-[11px] text-[#637d70]">
                Select a student to inspect day progress and evaluate Section 5 assignments
              </div>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <select
              value={selectedStudentId || ''}
              onChange={(e) => setSelectedStudentId(e.target.value || undefined)}
              className="field text-xs py-1.5 px-3 bg-white font-semibold"
            >
              {assignedStudents.length === 0 ? (
                <option value="">No assigned students yet</option>
              ) : (
                assignedStudents.map((st: any) => (
                  <option key={st.student_id} value={st.student_id}>
                    {st.full_name} ({st.progress}% done)
                  </option>
                ))
              )}
            </select>
          </div>
        </div>
      )}

      <PageTitle
        eyebrow={showTracksSection ? 'Curriculum Tracks' : 'Checklist Assignments'}
        title={showTracksSection ? 'Learning Tracks & Sequential Day Progression' : 'Profile & Checklist Assignments'}
        description={
          showTracksSection
            ? 'Main course modules have no lock system and can be accessed freely at any time. Submodules inside each module unlock sequentially upon daily assignment submissions.'
            : 'Complete each checklist task one by one. Complete all Resume Profile tasks to unlock LinkedIn Profile, GitHub Profile, and Digital Portfolio.'
        }
      />

      {/* Module Navigation Tabs (only when tracks are shown) */}
      {showTracksSection && tracks.length > 1 && (
        <div className="panel p-3.5 bg-white border border-[#dce6df] rounded-2xl flex flex-wrap items-center justify-between gap-3 shadow-2xs">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-bold uppercase tracking-wider text-[#345243] flex items-center gap-1.5 mr-1">
              <Layers size={14} className="text-[#255f46]" /> Modules:
            </span>
            <button
              type="button"
              onClick={() => setSelectedTrackId('ALL')}
              className={`px-3.5 py-1.5 rounded-xl text-xs font-bold transition flex items-center gap-1.5 ${
                selectedTrackId === 'ALL'
                  ? 'bg-[#255e46] text-white shadow-xs'
                  : 'bg-[#f4f7f4] text-[#42584d] hover:bg-[#e6efe9] border border-[#d8e3dc]'
              }`}
            >
              <span>All Modules</span>
              <span className={`text-[10px] px-1.5 py-0.2 rounded-full ${selectedTrackId === 'ALL' ? 'bg-white/20 text-white' : 'bg-[#e5eee7] text-[#2c5b48]'}`}>
                {tracks.length}
              </span>
            </button>
            {tracks.map((t: any) => {
              const isSelected = selectedTrackId === (t.trackId || t.id);
              return (
                <button
                  key={t.trackId || t.id}
                  type="button"
                  onClick={() => setSelectedTrackId(t.trackId || t.id)}
                  className={`px-3.5 py-1.5 rounded-xl text-xs font-bold transition flex items-center gap-2 ${
                    isSelected
                      ? 'bg-[#255e46] text-white shadow-xs ring-2 ring-[#255e46]/20'
                      : 'bg-[#f4f7f4] text-[#42584d] hover:bg-[#e6efe9] border border-[#d8e3dc]'
                  }`}
                >
                  <span>{t.name}</span>
                  <span className={`text-[10px] font-extrabold px-1.5 py-0.2 rounded-full ${isSelected ? 'bg-white/25 text-white' : 'bg-[#e5eee7] text-[#1e583f]'}`}>
                    {t.progress}%
                  </span>
                </button>
              );
            })}
          </div>

          <div className="text-[11px] font-semibold text-[#255f46] bg-[#edf6f1] px-3 py-1 rounded-full border border-[#cbe1d3]">
            🔓 No locks on modules · Access any module freely
          </div>
        </div>
      )}

      {showTracksSection && (tracks.length === 0 ? (
        <div className="panel p-8 bg-white border border-[#e1e8e1] rounded-2xl">
          <EmptyState
            title="Curriculum being prepared"
            detail="Learning tracks and daily classes will appear here once published."
            icon={Layers}
          />
        </div>
      ) : displayedTracks.length === 0 ? (
        <div className="panel p-8 bg-white border border-[#e1e8e1] rounded-2xl text-center text-xs text-[#72837a]">
          No tracks found in the selected module.
        </div>
      ) : (
        <div className="space-y-6">
          {displayedTracks.map((track: any) => (
            <div key={track.trackId} className="panel overflow-hidden bg-white border border-[#e4ebe4] rounded-2xl shadow-xs">
              {/* Track Header */}
              <div className="flex flex-wrap items-center justify-between border-b border-[#edf0ea] bg-[#fafbf9] px-5 py-4 gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="text-[10px] font-bold uppercase tracking-wider text-[#245842] bg-[#eef5f1] px-2 py-0.5 rounded">
                      Track {track.position}
                    </span>
                    <h3 className="display text-base font-bold text-[#23352e]">{track.name}</h3>
                  </div>
                  {track.description && (
                    <p className="mt-1 text-xs text-[#718279]">{track.description}</p>
                  )}
                </div>

                <div className="flex items-center gap-3">
                  <div className="text-right">
                    <span className="text-xs font-bold text-[#204938]">{track.progress}%</span>
                    <span className="text-[10px] text-[#718279] block">
                      {track.completedDays} / {track.totalDays} Days
                    </span>
                  </div>
                  <div className="h-2 w-24 bg-[#e8ece8] rounded-full overflow-hidden">
                    <div
                      className="h-full bg-[#275c47] rounded-full transition-all duration-300"
                      style={{ width: `${track.progress}%` }}
                    />
                  </div>
                </div>
              </div>

              {/* Days List */}
              <div className="divide-y divide-[#edf0ea]">
                {track.days.map((day: any) => {
                  const isCompleted = day.completed || day.status === 'completed';
                  const isAvailable = day.status === 'available';
                  const isLocked = day.status === 'locked' && !isFacultyOrAdmin;
                  const isPendingReview = day.status === 'pending_review';

                  const dayLink = `/learning-days/${day.id}${selectedStudentId ? `?student_id=${selectedStudentId}` : ''}`;

                  return (
                    <div
                      key={day.id}
                      className={`p-5 transition ${
                        isAvailable
                          ? 'bg-white hover:bg-[#fafbfa]'
                          : isCompleted
                          ? 'bg-[#fbfcfa]'
                          : 'bg-[#fafafa]'
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-4">
                        <div className="flex items-start gap-3">
                          <div
                            className={`grid h-9 w-9 shrink-0 place-items-center rounded-xl text-xs font-bold ${
                              isCompleted
                                ? 'bg-[#e2f3ea] text-[#1c5d3b]'
                                : isAvailable
                                ? 'bg-[#285d4b] text-white shadow-xs'
                                : isPendingReview
                                ? 'bg-[#fff5e5] text-[#8e5c1a]'
                                : 'bg-[#eef1ee] text-[#788880]'
                            }`}
                          >
                            {isCompleted ? <Check size={16} /> : day.dayNumber}
                          </div>

                          <div>
                            <div className="flex flex-wrap items-center gap-2">
                              <h4 className="text-xs font-bold text-[#23352e]">
                                Day {day.dayNumber}: {day.title}
                              </h4>
                              {isCompleted && (
                                <span className="inline-flex items-center gap-1 text-[10px] font-bold text-[#205e42] bg-[#e1f3ea] px-2 py-0.5 rounded border border-[#bde4ce]">
                                  <Check size={10} /> Completed
                                </span>
                              )}
                              {isPendingReview && (
                                <span className="inline-flex items-center gap-1 text-[10px] font-bold text-[#8c621f] bg-[#fdf4de] px-2 py-0.5 rounded border border-[#f5dc9e]">
                                  <Clock size={10} /> Under Review
                                </span>
                              )}
                              {isAvailable && (
                                <span className="inline-flex items-center gap-1 text-[10px] font-bold text-[#285d47] bg-[#eef5f1] px-2 py-0.5 rounded border border-[#d6e5dc]">
                                  Available Now
                                </span>
                              )}
                            </div>

                            <p className="text-[11px] text-[#6d7e75] mt-0.5">
                              {day.description || '5 Sections: Summary, Learning Videos, Resources, Tasks, and Section 5 Submission.'}
                            </p>
                          </div>
                        </div>

                        {/* Action Button */}
                        <div>
                          {isFacultyOrAdmin ? (
                            <Link
                              href={dayLink}
                              className="btn btn-outline text-xs py-1.5 px-3.5 flex items-center gap-1.5 font-bold"
                            >
                              <Eye size={13} /> Review Day & Section 5
                            </Link>
                          ) : isLocked ? (
                            <button
                              disabled
                              className="btn btn-disabled text-xs py-1.5 px-3.5 flex items-center gap-1.5 cursor-not-allowed opacity-60 font-semibold"
                              title="Submodule locked - Complete previous day in this module to unlock"
                            >
                              <Lock size={13} /> Submodule Locked
                            </button>
                          ) : (
                            <Link
                              href={dayLink}
                              className="btn btn-primary text-xs py-1.5 px-4 flex items-center gap-1.5 font-bold shadow-xs"
                            >
                              <Play size={13} /> {isCompleted ? 'Review Day' : 'Start Day'}
                            </Link>
                          )}
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      ))}

      {/* CHECKLIST ASSIGNMENTS SECTION */}
      {checklistAssignments.length > 0 && (
        <div className="space-y-6 pt-4">
          <ProfileProgressOverview
            items={checklistAssignments}
            selectedCategory={selectedChecklistCategory}
            onSelectCategory={setSelectedChecklistCategory}
          />

          <div className="space-y-4">
            <h2 className="text-lg font-bold text-[#0f172a] flex items-center gap-2">
              <CheckSquare size={18} className="text-[#0056d2]" />
              {selectedChecklistCategory
                ? `${selectedChecklistCategory} Checklist Assignments`
                : 'Checklist Assignments'}
            </h2>
            <div className="grid grid-cols-1 gap-4">
              {checklistAssignments
                .filter((item) => {
                  const matchesTrack =
                    selectedTrackId === 'ALL' ||
                    !item.track_id ||
                    item.track_id === selectedTrackId;
                  const matchesCat =
                    !selectedChecklistCategory ||
                    categoryMatches(item.category, selectedChecklistCategory);
                  return matchesTrack && matchesCat;
                })
                .map((item) => (
                  <ChecklistTaskCard
                    key={item.id}
                    item={item}
                    onStart={handleStartChecklist}
                    onSubmit={handleSubmitChecklist}
                    isStarting={startingChecklistId === item.id}
                    isSubmitting={submittingChecklistId === item.id}
                    readOnly={Boolean(isFacultyOrAdmin)}
                  />
                ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default StudentProgramView;
