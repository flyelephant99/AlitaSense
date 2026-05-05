/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  experimental: {
    typedRoutes: true,
  },
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: process.env.AGENT_URL
          ? `${process.env.AGENT_URL}/:path*`
          : "http://localhost:8000/:path*",
      },
    ];
  },
};

export default nextConfig;
