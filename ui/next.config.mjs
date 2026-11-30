import path from "node:path";

/** @type {import('next').NextConfig} */
const nextConfig = {
  // The repo root has its own package-lock.json for the renderer; without this
  // Next traces from there and warns about multiple lockfiles on every start.
  outputFileTracingRoot: path.resolve(process.cwd()),
};

export default nextConfig;
