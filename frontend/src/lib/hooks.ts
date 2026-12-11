"use client";

import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api, unwrap } from "./api";
import { useAuth } from "./auth";

export function useProvinces() {
  return useQuery({
    queryKey: ["provinces"],
    queryFn: () => unwrap(api.GET("/api/v1/regions/provinces")),
    staleTime: Infinity,
  });
}

export function useDistricts(provinceId: number | null | undefined) {
  return useQuery({
    queryKey: ["districts", provinceId],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/regions/provinces/{province_id}/districts", {
          params: { path: { province_id: provinceId as number } },
        }),
      ),
    enabled: !!provinceId,
    staleTime: Infinity,
  });
}

export function useNeighborhoods(districtId: number | null | undefined) {
  return useQuery({
    queryKey: ["neighborhoods", districtId],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/regions/districts/{district_id}/neighborhoods", {
          params: { path: { district_id: districtId as number } },
        }),
      ),
    enabled: !!districtId,
    staleTime: Infinity,
  });
}

export function useFacets() {
  return useQuery({
    queryKey: ["member-facets"],
    queryFn: () => unwrap(api.GET("/api/v1/members/facets")) as Promise<Record<string, string[]>>,
    staleTime: 60_000,
  });
}

/** Kullanıcının bölgesi sabitse (il/ilçe yöneticisi, gönüllü) seçicileri kilitlemek için. */
export function useRegionLock() {
  const { me } = useAuth();
  return { provinceId: me?.province_id ?? null, districtId: me?.district_id ?? null };
}

export function useDebounced<T>(value: T, ms = 400) {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}
