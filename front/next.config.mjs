/** @type {import('next').NextConfig} */
export default {
  reactStrictMode: true,
  poweredByHeader: false,
  output: "standalone", // small production image (see Dockerfile)
  // Build time, baked into the bundle so Settings can show which front-end build is live (set in Dockerfile / CI).
  env: { NEXT_PUBLIC_BUILD_TIME: process.env.BUILD_TIME || new Date().toISOString() },
  async headers() {
    return [{ source: "/(.*)", headers: [
      { key: "X-Frame-Options", value: "DENY" },
      { key: "X-Content-Type-Options", value: "nosniff" },
      { key: "Referrer-Policy", value: "no-referrer" },
    ] }];
  },
};
