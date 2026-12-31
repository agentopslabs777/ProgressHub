import React from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'wouter';
import { ChevronRight, Compass } from 'lucide-react';
import { interviewToolkitsApi } from '@/services/api';
import { EmptyState, ErrorState, LoadingState, PageTitle } from '@/components/common/UIComponents';

export function InterviewToolkitsPage() {
  const { data: toolkits = [], isLoading, isError, error, refetch } = useQuery({
    queryKey: ['interview_toolkits'],
    queryFn: interviewToolkitsApi.list,
    staleTime: 60000,
  });

  if (isLoading) return <LoadingState label="Loading Interview Tool Kits" />;
  if (isError) return <ErrorState error={(error as Error)?.message} retry={() => refetch()} />;

  return (
    <div className="space-y-6 max-w-5xl mx-auto pb-12">
      <PageTitle
        eyebrow="Interview Preparation"
        title="Interview Tool Kits"
        description="Day-wise Interactive Concept Explorer, Knowledge Check, and Quick Revision & Interview Prep links. Complete Day 1 to unlock Day 2."
      />

      {toolkits.length === 0 ? (
        <div className="panel p-8 bg-white border border-[#e2e8f0] rounded-2xl">
          <EmptyState
            title="No Interview Tool Kits available yet"
            detail="Interview Tool Kits published by your instructor will appear here."
            icon={Compass}
          />
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {toolkits.map((tk) => (
            <div
              key={tk.id}
              className="panel p-5 bg-white border border-[#e2e8f0] rounded-2xl space-y-4 flex flex-col justify-between"
            >
              <div className="space-y-2">
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <div className="p-2 rounded-xl bg-sky-50 text-sky-600">
                      <Compass size={18} />
                    </div>
                    <div>
                      <h3 className="text-sm font-bold text-[#0f172a]">{tk.title}</h3>
                      <span className="text-[11px] text-[#64748b]">
                        {tk.completed_days} / {tk.total_days} Days Completed
                      </span>
                    </div>
                  </div>
                  <span className="text-xs font-bold text-[#0056d2] bg-[#eff6ff] px-2.5 py-1 rounded-full">
                    {tk.progress}%
                  </span>
                </div>

                {tk.description && (
                  <p className="text-xs text-[#64748b]">{tk.description}</p>
                )}

                <div className="h-2 w-full bg-[#e2e8f0] rounded-full overflow-hidden">
                  <div
                    className="h-full bg-[#0056d2] rounded-full transition-all duration-300"
                    style={{ width: `${tk.progress}%` }}
                  />
                </div>
              </div>

              <Link
                href={`/interview-toolkits/${tk.id}`}
                className="btn text-xs font-bold bg-[#0056d2] hover:bg-[#0044a8] text-white py-2.5 px-4 rounded-xl flex items-center justify-center gap-1.5"
              >
                Open Tool Kit <ChevronRight size={14} />
              </Link>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export default InterviewToolkitsPage;
