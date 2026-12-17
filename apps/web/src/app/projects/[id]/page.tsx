import { Workbench } from "@/components/workbench/workbench";

export default async function ProjectPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <Workbench projectId={id} />;
}
