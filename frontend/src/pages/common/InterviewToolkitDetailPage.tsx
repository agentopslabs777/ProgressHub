import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useParams } from 'wouter';
import {
  ArrowLeft,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Compass,
  ExternalLink,
  HelpCircle,
  Layers,
  Lock,
  Plus,
  Sparkles,
  Trash2,
  Users,
} from 'lucide-react';
import {
  authApi,
  interviewToolkitsApi,
  studentsApi,
  type InterviewToolkitDay,
  type InterviewToolkitItem,
} from '@/services/api';
import { EmptyState, ErrorState, LoadingState, Modal, PageTitle } from '@/components/common/UIComponents';

function safeHref(url?: string | null): string {
  const trimmed = (url ?? '').trim();
  if (!trimmed) return '#';
  if (/^https?:\/\//i.test(trimmed)) return trimmed;
  if (/^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(trimmed)) return '#';
  return `https://${trimmed}`;
}

function itemBadge(itemType: string) {
  switch (itemType) {
    case 'concept_explorer':
      return { label: 'Interactive Concept Explorer', color: 'bg-sky-50 text-sky-700 border-sky-200', icon: Compass };
    case 'knowledge_check':
      return { label: 'Knowledge Check', color: 'bg-violet-50 text-violet-700 border-violet-200', icon: HelpCircle };
    case 'quick_revision':
      return { label: 'Quick Revision & Interview Prep', color: 'bg-amber-50 text-amber-800 border-amber-200', icon: Sparkles };
    default:
      return { label: 'Custom Concept', color: 'bg-slate-100 text-slate-700 border-slate-200', icon: BookOpen };
  }
}

export function InterviewToolkitDetailPage() {
  const { id = '' } = useParams<{ id: string }>();
  const queryClient = useQueryClient();

  const { data: user } = useQuery({
    queryKey: ['current_user'],
    queryFn: authApi.me,
  });

  const isAdmin = user?.role === 'admin';

  const {
    data: toolkit,
    isLoading,
    isError,
    error,
    refetch,
  } = useQuery({
    queryKey: ['interview_toolkit', id],
    queryFn: () => interviewToolkitsApi.get(id),
    enabled: !!id,
    staleTime: 60000,
  });

  // Module state (Admin & expand/collapse)
  const [addModuleOpen, setAddModuleOpen] = useState(false);
  const [moduleName, setModuleName] = useState('');
  const [moduleDesc, setModuleDesc] = useState('');
  const [moduleError, setModuleError] = useState('');
  const [expandedModules, setExpandedModules] = useState<Record<string, boolean>>({});

  // Add Day modal state (Admin)
  const [addDayOpen, setAddDayOpen] = useState(false);
  const [selectedModuleId, setSelectedModuleId] = useState<string>('');
  const [dayNumber, setDayNumber] = useState<number>(1);
  const [dayTitle, setDayTitle] = useState('');
  const [dayDesc, setDayDesc] = useState('');
  const [conceptUrl, setConceptUrl] = useState('');
  const [knowledgeUrl, setKnowledgeUrl] = useState('');
  const [revisionUrl, setRevisionUrl] = useState('');
  const [enableConcept, setEnableConcept] = useState(false);
  const [enableKnowledge, setEnableKnowledge] = useState(false);
  const [enableRevision, setEnableRevision] = useState(false);
  const [customDraftItems, setCustomDraftItems] = useState<Array<{ title: string; url: string }>>([]);
  const [dayError, setDayError] = useState('');

  // Add single item modal state (Admin)
  const [addItemDayId, setAddItemDayId] = useState<string | null>(null);
  const [newItemType, setNewItemType] = useState<string>('custom');
  const [newItemTitle, setNewItemTitle] = useState('');
  const [newItemUrl, setNewItemUrl] = useState('');
  const [newItemNotes, setNewItemNotes] = useState('');

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['interview_toolkit', id] });
    queryClient.invalidateQueries({ queryKey: ['interview_toolkits'] });
  };

  // Assign Students modal state (Admin)
  const [assignModalOpen, setAssignModalOpen] = useState(false);
  const [selectedStudentIds, setSelectedStudentIds] = useState<string[]>([]);

  const { data: allStudents = [] } = useQuery({
    queryKey: ['admin_students_for_toolkit'],
    queryFn: () => studentsApi.list(),
    enabled: Boolean(isAdmin && assignModalOpen),
  });

  const assignMutation = useMutation({
    mutationFn: (studentIds: string[]) => interviewToolkitsApi.assignStudents(id, studentIds),
    onSuccess: () => {
      invalidate();
      setSelectedStudentIds([]);
      setAssignModalOpen(false);
    },
    onError: (err: any) => alert(err?.message || 'Failed to assign students'),
  });

  const unassignMutation = useMutation({
    mutationFn: (studentId: string) => interviewToolkitsApi.unassignStudent(id, studentId),
    onSuccess: invalidate,
  });

  const addModuleMutation = useMutation({
    mutationFn: (payload: { name: string; description?: string | null }) =>
      interviewToolkitsApi.addModule(id, payload),
    onSuccess: () => {
      invalidate();
      setAddModuleOpen(false);
      setModuleName('');
      setModuleDesc('');
      setModuleError('');
    },
    onError: (err: any) => setModuleError(err?.message || 'Failed to add module'),
  });

  const deleteModuleMutation = useMutation({
    mutationFn: (moduleId: string) => interviewToolkitsApi.deleteModule(moduleId),
    onSuccess: invalidate,
    onError: (err: any) => alert(err?.message || 'Failed to delete module'),
  });

  const addDayMutation = useMutation({
    mutationFn: (payload: Parameters<typeof interviewToolkitsApi.addDay>[1]) =>
      interviewToolkitsApi.addDay(id, payload),
    onSuccess: () => {
      invalidate();
      setAddDayOpen(false);
      setDayTitle('');
      setDayDesc('');
      setConceptUrl('');
      setKnowledgeUrl('');
      setRevisionUrl('');
      setEnableConcept(false);
      setEnableKnowledge(false);
      setEnableRevision(false);
      setCustomDraftItems([]);
      setDayError('');
    },
    onError: (err: any) => setDayError(err?.message || 'Failed to add day'),
  });

  const deleteDayMutation = useMutation({
    mutationFn: (dayId: string) => interviewToolkitsApi.deleteDay(dayId),
    onSuccess: invalidate,
  });

  const addItemMutation = useMutation({
    mutationFn: ({ dayId, data }: { dayId: string; data: { item_type: string; title: string; url?: string | null; notes?: string | null } }) =>
      interviewToolkitsApi.addItem(dayId, data),
    onSuccess: () => {
      invalidate();
      setAddItemDayId(null);
      setNewItemTitle('');
      setNewItemUrl('');
      setNewItemNotes('');
    },
  });

  const deleteItemMutation = useMutation({
    mutationFn: (itemId: string) => interviewToolkitsApi.deleteItem(itemId),
    onSuccess: invalidate,
  });

  const completeDayMutation = useMutation({
    mutationFn: (dayId: string) => interviewToolkitsApi.completeDay(dayId),
    onSuccess: invalidate,
    onError: (err: any) => alert(err?.message || 'Failed to complete day'),
  });

  if (isLoading) return <LoadingState label="Loading Interview Tool Kit" />;
  if (isError || !toolkit) return <ErrorState error={(error as Error)?.message} retry={() => refetch()} />;

  const modules = toolkit.modules || [];
  const ungroupedDays = toolkit.days.filter((d) => !d.module_id);

  const openAddDayModal = (moduleId = '') => {
    setSelectedModuleId(moduleId);
    setDayNumber((toolkit.days?.length || 0) + 1);
    setDayTitle('');
    setDayDesc('');
    setConceptUrl('');
    setKnowledgeUrl('');
    setRevisionUrl('');
    setEnableConcept(false);
    setEnableKnowledge(false);
    setEnableRevision(false);
    setCustomDraftItems([]);
    setDayError('');
    setAddDayOpen(true);
  };

  const toggleExpandModule = (moduleId: string) => {
    setExpandedModules((prev) => ({ ...prev, [moduleId]: prev[moduleId] === false }));
  };

  const collapseOrExpandAllModules = (expand: boolean) => {
    const next: Record<string, boolean> = {};
    modules.forEach((m) => {
      next[m.id] = expand;
    });
    setExpandedModules(next);
  };

  const renderDayCard = (day: InterviewToolkitDay) => (
    <div
      key={day.id}
      className={`panel rounded-2xl border p-5 space-y-4 ${
        day.unlocked
          ? 'bg-white border-[#e2e8f0]'
          : 'bg-[#f8fafc] border-[#e2e8f0] opacity-80'
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#f1f5f9] pb-3">
        <div className="flex items-center gap-3">
          <div
            className={`w-9 h-9 rounded-xl flex items-center justify-center text-xs font-bold ${
              day.completed
                ? 'bg-emerald-100 text-emerald-700'
                : day.unlocked
                ? 'bg-[#0056d2] text-white'
                : 'bg-slate-200 text-slate-500'
            }`}
          >
            {day.completed ? <CheckCircle2 size={16} /> : `D${day.day_number}`}
          </div>
          <div>
            <h3 className="text-sm font-bold text-[#0f172a]">
              Day {day.day_number}: {day.title}
            </h3>
            {day.description && (
              <p className="text-xs text-[#64748b] mt-0.5">{day.description}</p>
            )}
          </div>
        </div>

        <div className="flex items-center gap-2">
          {isAdmin ? (
            <>
              <button
                type="button"
                onClick={() => {
                  setAddItemDayId(day.id);
                  setNewItemType('custom');
                  setNewItemTitle('');
                  setNewItemUrl('');
                  setNewItemNotes('');
                }}
                className="btn btn-soft text-xs font-semibold flex items-center gap-1 text-[#0056d2]"
              >
                <Plus size={13} /> Add Item
              </button>
              <button
                type="button"
                onClick={() => {
                  if (confirm(`Delete Day ${day.day_number}?`)) {
                    deleteDayMutation.mutate(day.id);
                  }
                }}
                className="p-1.5 text-slate-400 hover:text-rose-600 hover:bg-rose-50 rounded-lg transition"
              >
                <Trash2 size={15} />
              </button>
            </>
          ) : !day.unlocked ? (
            <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-600 bg-slate-100 px-3 py-1.5 rounded-xl border border-slate-200">
              <Lock size={13} /> Complete Day {day.day_number - 1} to Unlock
            </span>
          ) : day.completed ? (
            <span className="inline-flex items-center gap-1.5 text-xs font-bold text-emerald-700 bg-emerald-50 px-3 py-1.5 rounded-xl border border-emerald-200">
              <CheckCircle2 size={14} /> Completed
            </span>
          ) : (
            <button
              type="button"
              disabled={completeDayMutation.isPending}
              onClick={() => completeDayMutation.mutate(day.id)}
              className="btn text-xs font-bold bg-emerald-600 hover:bg-emerald-700 text-white px-4 py-2 rounded-xl flex items-center gap-1.5"
            >
              <CheckCircle2 size={14} />
              {completeDayMutation.isPending ? 'Completing...' : `Complete Day ${day.day_number}`}
            </button>
          )}
        </div>
      </div>

      {/* Day Items */}
      {!day.unlocked && !isAdmin ? (
        <div className="py-4 text-center text-xs text-[#64748b]">
          This day is locked. Click <strong>Complete Day {day.day_number - 1}</strong> above to unlock these concept links.
        </div>
      ) : day.items.length === 0 ? (
        <div className="py-3 text-xs text-[#64748b]">No links added for this day yet.</div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {day.items.map((item: InterviewToolkitItem) => {
            const meta = itemBadge(item.item_type);
            const IconComp = meta.icon;
            return (
              <div
                key={item.id}
                className="p-3.5 rounded-xl border border-[#e2e8f0] bg-[#f8fafc] flex flex-col justify-between gap-3"
              >
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className={`inline-flex items-center gap-1 text-[10px] font-bold px-2 py-0.5 rounded-full border ${meta.color}`}>
                      <IconComp size={11} /> {meta.label}
                    </span>
                    {isAdmin && (
                      <button
                        type="button"
                        onClick={() => deleteItemMutation.mutate(item.id)}
                        className="p-1 text-slate-400 hover:text-rose-600 rounded"
                        title="Delete item"
                      >
                        <Trash2 size={13} />
                      </button>
                    )}
                  </div>
                  <div className="text-xs font-bold text-[#0f172a]">{item.title}</div>
                  {item.notes && (
                    <p className="text-[11px] text-[#64748b]">{item.notes}</p>
                  )}
                </div>

                {item.url && (
                  <a
                    href={safeHref(item.url)}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center justify-center gap-1.5 text-xs font-semibold text-white bg-[#0056d2] hover:bg-[#0044a8] py-2 px-3 rounded-lg transition"
                  >
                    <ExternalLink size={12} /> Open Link
                  </a>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );

  return (
    <div className="space-y-6 max-w-5xl mx-auto pb-12">
      <div>
        <Link
          href={isAdmin ? '/programs' : '/interview-toolkits'}
          className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#6e7e76] hover:text-[#235341]"
        >
          <ArrowLeft size={14} /> Back to {isAdmin ? 'Programs & Tool Kits' : 'Interview Tool Kits'}
        </Link>
      </div>

      <PageTitle
        eyebrow="Interview Tool Kit"
        title={toolkit.title}
        description={toolkit.description || 'Day-by-day concepts, knowledge checks, and quick revision links.'}
        action={
          isAdmin ? (
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => {
                  setSelectedStudentIds([]);
                  setAssignModalOpen(true);
                }}
                className="btn btn-soft text-xs font-bold flex items-center gap-1.5 text-[#0056d2] border-[#bfdbfe]"
              >
                <Users size={14} /> Assign Students ({toolkit.assigned_students?.length || 0})
              </button>
              <button
                type="button"
                onClick={() => {
                  setModuleName('');
                  setModuleDesc('');
                  setModuleError('');
                  setAddModuleOpen(true);
                }}
                className="btn btn-soft text-xs font-bold flex items-center gap-1.5 text-[#0f172a] border-[#cbd5e1]"
              >
                <Layers size={14} /> Add Module
              </button>
              <button
                type="button"
                onClick={() => openAddDayModal()}
                className="btn text-xs font-bold bg-[#0056d2] hover:bg-[#0044a8] text-white flex items-center gap-1.5"
              >
                <Plus size={14} /> Add Day
              </button>
            </div>
          ) : (
            <div className="px-4 py-2 rounded-xl bg-white border border-[#e2e8f0] text-xs font-bold text-[#0f172a]">
              {toolkit.completed_days} / {toolkit.total_days} Days Completed ({toolkit.progress}%)
            </div>
          )
        }
      />

      {modules.length === 0 && toolkit.days.length === 0 ? (
        <div className="panel p-8 bg-white border border-[#e2e8f0] rounded-2xl">
          <EmptyState
            title="No modules or days added yet"
            detail={
              isAdmin
                ? 'Click "+ Add Module" to organize your toolkit into modules (just like courses), or click "+ Add Day" to add Day 1 directly.'
                : 'Modules and days will appear here once published.'
            }
            icon={Compass}
          />
        </div>
      ) : (
        <div className="space-y-6">
          {modules.length > 0 && (
            <div className="flex items-center justify-between px-1">
              <span className="text-xs font-semibold text-[#64748b]">
                {modules.length} Module{modules.length === 1 ? '' : 's'}
              </span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => collapseOrExpandAllModules(false)}
                  className="text-xs font-semibold text-[#475569] hover:text-[#1e293b] bg-white hover:bg-slate-50 px-2.5 py-1 rounded-md border border-slate-200 transition flex items-center gap-1"
                >
                  <ChevronUp size={13} /> Hide All Modules
                </button>
                <button
                  type="button"
                  onClick={() => collapseOrExpandAllModules(true)}
                  className="text-xs font-semibold text-[#0056d2] hover:bg-[#eff6ff] bg-white px-2.5 py-1 rounded-md border border-slate-200 transition flex items-center gap-1"
                >
                  <ChevronDown size={13} /> Show All Modules
                </button>
              </div>
            </div>
          )}

          {modules.map((mod) => {
            const isModuleExpanded = expandedModules[mod.id] !== false;
            return (
              <div key={mod.id} className="space-y-4">
                {/* Module Header */}
                <div className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 rounded-xl bg-white border border-[#e2e8f0] shadow-2xs">
                  <button
                    type="button"
                    onClick={() => toggleExpandModule(mod.id)}
                    className="flex items-center gap-2 text-left flex-1 cursor-pointer group"
                    title={isModuleExpanded ? 'Hide Module Days' : 'Show Module Days'}
                  >
                    {isModuleExpanded ? (
                      <ChevronUp size={16} className="text-[#475569] group-hover:text-[#0056d2] shrink-0" />
                    ) : (
                      <ChevronDown size={16} className="text-[#475569] group-hover:text-[#0056d2] shrink-0" />
                    )}
                    <div>
                      <h3 className="text-sm font-bold text-[#334155] group-hover:text-[#0056d2] uppercase tracking-wider transition">
                        {mod.name} ({mod.days?.length || 0} {mod.days?.length === 1 ? 'Day' : 'Days'})
                      </h3>
                      {mod.description && (
                        <p className="text-[11px] text-[#64748b] mt-0.5">{mod.description}</p>
                      )}
                    </div>
                  </button>
                  <div className="flex items-center gap-3">
                    {isAdmin && (
                      <>
                        <button
                          type="button"
                          onClick={() => {
                            setExpandedModules((prev) => ({ ...prev, [mod.id]: true }));
                            openAddDayModal(mod.id);
                          }}
                          className="text-xs font-semibold text-[#0056d2] hover:underline flex items-center gap-1"
                        >
                          <Plus size={13} /> Add Day
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            if (
                              confirm(
                                `Are you sure you want to delete the module "${mod.name}" and all its days? This cannot be undone.`
                              )
                            ) {
                              deleteModuleMutation.mutate(mod.id);
                            }
                          }}
                          className="text-xs font-semibold text-rose-600 hover:text-rose-700 hover:underline flex items-center gap-1"
                          title="Delete Module"
                        >
                          <Trash2 size={13} /> Delete Module
                        </button>
                      </>
                    )}
                    <button
                      type="button"
                      onClick={() => toggleExpandModule(mod.id)}
                      className="p-1.5 text-[#475569] hover:text-[#1e293b] hover:bg-[#f1f5f9] rounded-md transition flex items-center gap-1 text-xs font-semibold"
                    >
                      <span>{isModuleExpanded ? 'Hide' : 'Show'}</span>
                      {isModuleExpanded ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
                    </button>
                  </div>
                </div>

                {isModuleExpanded && (
                  <div className="space-y-4">
                    {mod.days && mod.days.length > 0 ? (
                      mod.days.map((day) => renderDayCard(day))
                    ) : (
                      <div className="panel p-6 bg-white border border-dashed border-[#cbd5e1] rounded-2xl text-center text-xs text-[#64748b]">
                        No days added to this module yet.
                        {isAdmin && (
                          <button
                            type="button"
                            onClick={() => openAddDayModal(mod.id)}
                            className="ml-2 font-semibold text-[#0056d2] hover:underline"
                          >
                            + Add Day to {mod.name}
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}

          {ungroupedDays.length > 0 && (
            <div className="space-y-4">
              {modules.length > 0 && (
                <div className="px-1 text-xs font-bold text-[#64748b] uppercase tracking-wider">
                  Standalone Days
                </div>
              )}
              {ungroupedDays.map((day) => renderDayCard(day))}
            </div>
          )}
        </div>
      )}

      {/* ADMIN: ADD MODULE MODAL */}
      {addModuleOpen && (
        <Modal title="Add Module" onClose={() => setAddModuleOpen(false)}>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              setModuleError('');
              if (!moduleName.trim()) {
                setModuleError('Please enter a module name.');
                return;
              }
              addModuleMutation.mutate({
                name: moduleName.trim(),
                description: moduleDesc.trim() || null,
              });
            }}
            className="space-y-4 text-xs"
          >
            {moduleError && (
              <div className="rounded-lg bg-[#faecea] p-2.5 text-xs font-medium text-[#b8483d] border border-[#f5c4be]">
                {moduleError}
              </div>
            )}
            <div>
              <label className="mb-1 block font-semibold text-[#334155]">Module Name *</label>
              <input
                type="text"
                required
                value={moduleName}
                onChange={(e) => setModuleName(e.target.value)}
                placeholder="e.g. Module 1: LLM Foundations & Prompt Engineering"
                className="field text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block font-semibold text-[#334155]">Module Description (Optional)</label>
              <textarea
                rows={3}
                value={moduleDesc}
                onChange={(e) => setModuleDesc(e.target.value)}
                placeholder="Description of concepts and skills covered in this module…"
                className="field text-xs"
              />
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setAddModuleOpen(false)}
                className="btn btn-soft text-xs font-semibold"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={addModuleMutation.isPending}
                className="btn text-xs font-bold bg-[#0056d2] hover:bg-[#0044a8] text-white"
              >
                {addModuleMutation.isPending ? 'Creating…' : 'Create Module'}
              </button>
            </div>
          </form>
        </Modal>
      )}

      {/* ADMIN: ADD DAY MODAL */}
      {addDayOpen && (
        <Modal title="Add Tool Kit Day" onClose={() => setAddDayOpen(false)} maxWidth="max-w-2xl">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              setDayError('');
              if (!dayTitle.trim()) {
                setDayError('Please enter a day title.');
                return;
              }
              const items: Array<{ item_type: string; title: string; url?: string | null }> = [];
              if (enableConcept && conceptUrl.trim()) {
                items.push({
                  item_type: 'concept_explorer',
                  title: 'Interactive Concept Explorer',
                  url: conceptUrl.trim(),
                });
              }
              if (enableKnowledge && knowledgeUrl.trim()) {
                items.push({
                  item_type: 'knowledge_check',
                  title: 'Knowledge Check',
                  url: knowledgeUrl.trim(),
                });
              }
              if (enableRevision && revisionUrl.trim()) {
                items.push({
                  item_type: 'quick_revision',
                  title: 'Quick Revision & Interview Prep',
                  url: revisionUrl.trim(),
                });
              }
              for (const c of customDraftItems) {
                if (c.title.trim()) {
                  items.push({
                    item_type: 'custom',
                    title: c.title.trim(),
                    url: c.url.trim() || null,
                  });
                }
              }

              addDayMutation.mutate({
                day_number: dayNumber,
                module_id: selectedModuleId || null,
                title: dayTitle.trim(),
                description: dayDesc.trim() || null,
                published: true,
                items,
              });
            }}
            className="space-y-4 text-xs max-h-[75vh] overflow-y-auto pr-1"
          >
            {dayError && (
              <div className="rounded-lg bg-[#faecea] p-2.5 text-xs font-medium text-[#b8483d] border border-[#f5c4be]">
                {dayError}
              </div>
            )}

            {modules.length > 0 && (
              <div>
                <label className="mb-1 block font-semibold text-[#334155]">Module (Optional)</label>
                <select
                  value={selectedModuleId}
                  onChange={(e) => setSelectedModuleId(e.target.value)}
                  className="field text-xs bg-white"
                >
                  <option value="">Standalone (No Module)</option>
                  {modules.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.name}
                    </option>
                  ))}
                </select>
              </div>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
              <div>
                <label className="mb-1 block font-semibold text-[#334155]">Day #</label>
                <input
                  type="number"
                  min={1}
                  required
                  value={dayNumber}
                  onChange={(e) => setDayNumber(Number(e.target.value) || 1)}
                  className="field text-xs"
                />
              </div>
              <div className="sm:col-span-3">
                <label className="mb-1 block font-semibold text-[#334155]">Day Title *</label>
                <input
                  type="text"
                  required
                  value={dayTitle}
                  onChange={(e) => setDayTitle(e.target.value)}
                  placeholder="e.g. Arrays, Hashing & Two Pointers"
                  className="field text-xs"
                />
              </div>
            </div>

            <div>
              <label className="mb-1 block font-semibold text-[#334155]">Description (Optional)</label>
              <input
                type="text"
                value={dayDesc}
                onChange={(e) => setDayDesc(e.target.value)}
                placeholder="Key concepts covered on this day..."
                className="field text-xs"
              />
            </div>

            <div className="space-y-2.5">
              <div className="font-bold text-[#0f172a]">Select Sections to Include</div>

              <div className="p-3 bg-[#f8fafc] rounded-xl border border-[#e2e8f0] space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <label className="font-bold text-sky-800 flex items-center gap-1.5 text-xs">
                    <Compass size={13} /> 1. Interactive Concept Explorer URL
                  </label>
                  <label className="flex items-center gap-1.5 cursor-pointer text-[11px] font-semibold text-[#475569]">
                    <input
                      type="checkbox"
                      checked={enableConcept}
                      onChange={(e) => setEnableConcept(e.target.checked)}
                      className="rounded text-[#0056d2]"
                    />
                    <span>Include</span>
                  </label>
                </div>
                {enableConcept && (
                  <input
                    type="text"
                    value={conceptUrl}
                    onChange={(e) => setConceptUrl(e.target.value)}
                    placeholder="https://..."
                    className="field text-xs bg-white"
                  />
                )}
              </div>

              <div className="p-3 bg-[#f8fafc] rounded-xl border border-[#e2e8f0] space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <label className="font-bold text-violet-800 flex items-center gap-1.5 text-xs">
                    <HelpCircle size={13} /> 2. Knowledge Check URL
                  </label>
                  <label className="flex items-center gap-1.5 cursor-pointer text-[11px] font-semibold text-[#475569]">
                    <input
                      type="checkbox"
                      checked={enableKnowledge}
                      onChange={(e) => setEnableKnowledge(e.target.checked)}
                      className="rounded text-[#0056d2]"
                    />
                    <span>Include</span>
                  </label>
                </div>
                {enableKnowledge && (
                  <input
                    type="text"
                    value={knowledgeUrl}
                    onChange={(e) => setKnowledgeUrl(e.target.value)}
                    placeholder="https://..."
                    className="field text-xs bg-white"
                  />
                )}
              </div>

              <div className="p-3 bg-[#f8fafc] rounded-xl border border-[#e2e8f0] space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <label className="font-bold text-amber-800 flex items-center gap-1.5 text-xs">
                    <Sparkles size={13} /> 3. Quick Revision & Interview Prep URL
                  </label>
                  <label className="flex items-center gap-1.5 cursor-pointer text-[11px] font-semibold text-[#475569]">
                    <input
                      type="checkbox"
                      checked={enableRevision}
                      onChange={(e) => setEnableRevision(e.target.checked)}
                      className="rounded text-[#0056d2]"
                    />
                    <span>Include</span>
                  </label>
                </div>
                {enableRevision && (
                  <input
                    type="text"
                    value={revisionUrl}
                    onChange={(e) => setRevisionUrl(e.target.value)}
                    placeholder="https://..."
                    className="field text-xs bg-white"
                  />
                )}
              </div>
            </div>

            {/* Custom items */}
            <div className="space-y-2 p-3.5 rounded-xl bg-[#f8fafc] border border-[#e2e8f0]">
              <div className="flex items-center justify-between">
                <span className="font-bold text-[#0f172a]">Custom Items (Create Your Own)</span>
                <button
                  type="button"
                  onClick={() => setCustomDraftItems((prev) => [...prev, { title: '', url: '' }])}
                  className="text-xs font-semibold text-[#0056d2] hover:underline flex items-center gap-1"
                >
                  <Plus size={12} /> Add Custom Item
                </button>
              </div>
              {customDraftItems.map((c, idx) => (
                <div key={idx} className="grid grid-cols-1 sm:grid-cols-2 gap-2 items-center bg-white p-2 rounded-lg border border-[#e2e8f0]">
                  <input
                    type="text"
                    placeholder="Custom title..."
                    value={c.title}
                    onChange={(e) => {
                      const val = e.target.value;
                      setCustomDraftItems((prev) => prev.map((it, i) => (i === idx ? { ...it, title: val } : it)));
                    }}
                    className="field text-xs"
                  />
                  <div className="flex items-center gap-1.5">
                    <input
                      type="text"
                      placeholder="https://..."
                      value={c.url}
                      onChange={(e) => {
                        const val = e.target.value;
                        setCustomDraftItems((prev) => prev.map((it, i) => (i === idx ? { ...it, url: val } : it)));
                      }}
                      className="field text-xs flex-1"
                    />
                    <button
                      type="button"
                      onClick={() => setCustomDraftItems((prev) => prev.filter((_, i) => i !== idx))}
                      className="p-1 text-slate-400 hover:text-rose-600"
                    >
                      <Trash2 size={13} />
                    </button>
                  </div>
                </div>
              ))}
            </div>

            <div className="flex justify-end gap-2 pt-2 border-t border-[#edf0ea]">
              <button type="button" className="btn btn-soft text-xs" onClick={() => setAddDayOpen(false)}>
                Cancel
              </button>
              <button
                type="submit"
                disabled={addDayMutation.isPending}
                className="btn text-xs font-bold bg-[#0056d2] hover:bg-[#0044a8] text-white"
              >
                {addDayMutation.isPending ? 'Adding...' : 'Save Day'}
              </button>
            </div>
          </form>
        </Modal>
      )}

      {/* ADMIN: ADD ITEM TO EXISTING DAY MODAL */}
      {addItemDayId && (
        <Modal title="Add Tool Kit Item" onClose={() => setAddItemDayId(null)}>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (!newItemTitle.trim()) return;
              addItemMutation.mutate({
                dayId: addItemDayId,
                data: {
                  item_type: newItemType,
                  title: newItemTitle.trim(),
                  url: newItemUrl.trim() || null,
                  notes: newItemNotes.trim() || null,
                },
              });
            }}
            className="space-y-3 text-xs"
          >
            <div>
              <label className="mb-1 block font-semibold text-[#334155]">Type</label>
              <select
                value={newItemType}
                onChange={(e) => {
                  const t = e.target.value;
                  setNewItemType(t);
                  if (t === 'concept_explorer') setNewItemTitle('Interactive Concept Explorer');
                  else if (t === 'knowledge_check') setNewItemTitle('Knowledge Check');
                  else if (t === 'quick_revision') setNewItemTitle('Quick Revision & Interview Prep');
                }}
                className="field text-xs"
              >
                <option value="concept_explorer">1. Interactive Concept Explorer</option>
                <option value="knowledge_check">2. Knowledge Check</option>
                <option value="quick_revision">3. Quick Revision & Interview Prep</option>
                <option value="custom">Custom (Create Your Own)</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block font-semibold text-[#334155]">Title *</label>
              <input
                type="text"
                required
                value={newItemTitle}
                onChange={(e) => setNewItemTitle(e.target.value)}
                placeholder="Item title..."
                className="field text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block font-semibold text-[#334155]">Link URL</label>
              <input
                type="text"
                value={newItemUrl}
                onChange={(e) => setNewItemUrl(e.target.value)}
                placeholder="https://..."
                className="field text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block font-semibold text-[#334155]">Notes (Optional)</label>
              <textarea
                rows={2}
                value={newItemNotes}
                onChange={(e) => setNewItemNotes(e.target.value)}
                placeholder="Optional short note..."
                className="field text-xs"
              />
            </div>
            <div className="flex justify-end gap-2 pt-2 border-t border-[#edf0ea]">
              <button type="button" className="btn btn-soft text-xs" onClick={() => setAddItemDayId(null)}>
                Cancel
              </button>
              <button
                type="submit"
                disabled={addItemMutation.isPending}
                className="btn text-xs font-bold bg-[#0056d2] hover:bg-[#0044a8] text-white"
              >
                {addItemMutation.isPending ? 'Saving...' : 'Add Item'}
              </button>
            </div>
          </form>
        </Modal>
      )}

      {/* ADMIN: ASSIGN STUDENTS MODAL */}
      {assignModalOpen && (
        <Modal title="Assign Interview Tool Kit to Students" onClose={() => setAssignModalOpen(false)}>
          <div className="space-y-4 text-xs">
            {/* Currently assigned students */}
            <div className="space-y-2">
              <div className="font-bold text-[#0f172a]">
                Assigned Students ({toolkit.assigned_students?.length || 0})
              </div>
              {(!toolkit.assigned_students || toolkit.assigned_students.length === 0) ? (
                <div className="p-3 rounded-lg bg-[#f8fafc] border border-[#e2e8f0] text-[#64748b]">
                  No students assigned yet. Students cannot see this tool kit until you assign it.
                </div>
              ) : (
                <div className="space-y-1.5 max-h-40 overflow-y-auto pr-1">
                  {toolkit.assigned_students.map((st) => (
                    <div
                      key={st.id}
                      className="flex items-center justify-between gap-2 p-2 rounded-lg bg-[#f8fafc] border border-[#e2e8f0]"
                    >
                      <div>
                        <span className="font-semibold text-[#0f172a]">{st.full_name}</span>
                        <span className="text-[#64748b] ml-1.5">({st.email})</span>
                      </div>
                      <button
                        type="button"
                        onClick={() => unassignMutation.mutate(st.id)}
                        className="text-[11px] font-semibold text-rose-600 hover:underline"
                      >
                        Unassign
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Select students to assign */}
            <div className="space-y-2 border-t border-[#edf0ea] pt-3">
              <div className="font-bold text-[#0f172a]">Add Students</div>
              <div className="space-y-1.5 max-h-48 overflow-y-auto pr-1">
                {allStudents
                  .filter((s: any) => !toolkit.assigned_students?.some((a) => a.id === s.id))
                  .map((s: any) => (
                    <label
                      key={s.id}
                      className="flex items-center gap-2.5 p-2 rounded-lg border border-[#e2e8f0] hover:bg-[#f8fafc] cursor-pointer"
                    >
                      <input
                        type="checkbox"
                        checked={selectedStudentIds.includes(s.id)}
                        onChange={(e) => {
                          if (e.target.checked) {
                            setSelectedStudentIds((prev) => [...prev, s.id]);
                          } else {
                            setSelectedStudentIds((prev) => prev.filter((sid) => sid !== s.id));
                          }
                        }}
                        className="rounded text-[#0056d2]"
                      />
                      <div>
                        <span className="font-semibold text-[#0f172a]">{s.fullName || s.full_name}</span>
                        <span className="text-[#64748b] ml-1.5">({s.email})</span>
                      </div>
                    </label>
                  ))}
              </div>
            </div>

            <div className="flex justify-end gap-2 pt-2 border-t border-[#edf0ea]">
              <button type="button" className="btn btn-soft text-xs" onClick={() => setAssignModalOpen(false)}>
                Close
              </button>
              <button
                type="button"
                disabled={selectedStudentIds.length === 0 || assignMutation.isPending}
                onClick={() => assignMutation.mutate(selectedStudentIds)}
                className="btn text-xs font-bold bg-[#0056d2] hover:bg-[#0044a8] text-white disabled:opacity-50"
              >
                {assignMutation.isPending ? 'Assigning...' : `Assign Selected (${selectedStudentIds.length})`}
              </button>
            </div>
          </div>
        </Modal>
      )}
    </div>
  );
}

export default InterviewToolkitDetailPage;
