import path from "node:path";

/** @type {import('next').NextConfig} */
const nextConfig = {
  // The Python app serves ui/out, so one process runs the whole tool and the
  // person using it needs no Node install.
  output: "export",
  // The repo root has its own package-lock.json for the renderer; without this
  // Next traces from there and warns about multiple lockfiles on every start.
  outputFileTracingRoot: path.resolve(process.cwd()),
};

export default nextConfig;
