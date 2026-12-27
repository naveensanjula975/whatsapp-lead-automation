"use client";

import { useMutation } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { download } from "@/lib/api";
import { useBusiness } from "@/lib/session";

interface Props {
  path: string;
  filename: string;
  query?: Record<string, string>;
  children?: string;
}

export function ExportButton({ path, filename, query, children = "Export CSV" }: Props) {
  const { base } = useBusiness();
  const run = useMutation({
    mutationFn: () => download(`${base}${path}`, filename, query),
    onError: (error) => toast.error(error.message),
  });
  return (
    <Button variant="outline" disabled={run.isPending} onClick={() => run.mutate()}>
      <Download /> {run.isPending ? "Exporting" : children}
    </Button>
  );
}
