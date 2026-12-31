import React, { useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { CheckSquare } from 'lucide-react';
import { checklistAssignmentsApi } from '@/services/api';
import { EmptyState, ErrorState, LoadingState, PageTitle } from '@/components/common/UIComponents';
import { ChecklistTaskCard } from '@/components/checklist/ChecklistTaskCard';
import { ProfileProgressOverview } from '@/components/checklist/ProfileProgressOverview';
import { categoryMatches } from '@/lib/checklistProgress';

export function ProfileAssignmentsPage() {
  const queryClient = useQueryClient();
  const [selectedCategory, setSelectedCategory] = useState<string | null>(null);
  const [startingId, setStartingId] = useState<string | null>(null);
  const [submittingId, setSubmittingId] = useState<string | null>(null);

  const {
    data: items = [],
    isLoading,
    isError,
    error,
    refetch,
  } = useQuery({
    queryKey: ['student_checklist_assignments'],
    queryFn: () => checklistAssignmentsApi.listMine(),
  });

  const invalidateAll = () => {
    queryClient.invalidateQueries({ queryKey: ['student_checklist_assignments'] });
    queryClient.invalidateQueries({ queryKey: ['program_checklist_assignments'] });
    queryClient.invalidateQueries({ queryKey: ['reward_wallet'] });
  };

  const startMutation = useMutation({
    mutationFn: (templateId: string) => checklistAssignmentsApi.start(templateId),
    onSuccess: () => invalidateAll(),
  });

  const submitMutation = useMutation({
    mutationFn: ({ templateId, steps }: { templateId: string; steps: string[] }) =>
      checklistAssignmentsApi.submit(templateId, steps),
    onSuccess: () => invalidateAll(),
  });

  const handleStart = async (templateId: string) => {
    setStartingId(templateId);
    try {
      await startMutation.mutateAsync(templateId);
    } finally {
      setStartingId(null);
    }
  };

  const handleSubmit = async (templateId: string, steps: string[]) => {
    setSubmittingId(templateId);
    try {
      await submitMutation.mutateAsync({ templateId, steps });
    } finally {
      setSubmittingId(null);
    }
  };

  const filteredItems = useMemo(() => {
    if (!selectedCategory) return items;
    return items.filter((item) => categoryMatches(item.category, selectedCategory));
  }, [items, selectedCategory]);

  if (isLoading) return <LoadingState label="Loading profile checklist assignments" />;
  if (isError) return <ErrorState error={(error as Error)?.message} retry={() => refetch()} />;

  return (
    <div className="space-y-8 max-w-6xl mx-auto pb-12">
      <PageTitle
        eyebrow="Career Readiness"
        title="Profile Assignments"
        description="Complete your Resume, LinkedIn, GitHub, and Digital Portfolio checklists step by step."
      />

      {items.length > 0 && (
        <ProfileProgressOverview
          items={items}
          selectedCategory={selectedCategory}
          onSelectCategory={setSelectedCategory}
        />
      )}

      <div className="space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-base font-bold text-[#0f172a] flex items-center gap-2">
            <CheckSquare size={18} className="text-[#0056d2]" />
            {selectedCategory ? `${selectedCategory} Assignments` : 'All Checklist Assignments'}
            <span className="text-xs font-semibold text-[#64748b]">
              ({filteredItems.length})
            </span>
          </h2>
        </div>

        {filteredItems.length === 0 ? (
          <div className="panel p-8 bg-white border border-[#e2e8f0] rounded-2xl">
            <EmptyState
              title="No checklist assignments yet"
              detail={
                selectedCategory
                  ? `No checklist assignments configured under ${selectedCategory}.`
                  : 'Checklist assignments added by your instructor will appear here.'
              }
              icon={CheckSquare}
            />
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-4">
            {filteredItems.map((item) => (
              <ChecklistTaskCard
                key={item.id}
                item={item}
                onStart={handleStart}
                onSubmit={handleSubmit}
                isStarting={startingId === item.id}
                isSubmitting={submittingId === item.id}
              />
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

export default ProfileAssignmentsPage;
