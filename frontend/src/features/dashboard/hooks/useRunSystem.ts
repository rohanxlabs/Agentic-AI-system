"use client";

import { useMutation, type UseMutationOptions } from "@tanstack/react-query";
import { runSystem } from "@/services/api";
import type { RunRequest, RunResult } from "@/types";

export function useRunSystem(
  options?: UseMutationOptions<RunResult, Error, RunRequest>
) {
  return useMutation({
    mutationFn: runSystem,
    ...options,
  });
}
