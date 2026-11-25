import { NextResponse, type NextRequest } from "next/server";

// Sends visitors with no session cookie to login before the page loads. It cannot tell whether
// the session is still valid; a 401 not_signed_in from the API is the real check.
export function proxy(request: NextRequest) {
  if (request.cookies.has("rc_session")) return NextResponse.next();
  const login = new URL("/login", request.url);
  login.searchParams.set("next", request.nextUrl.pathname + request.nextUrl.search);
  return NextResponse.redirect(login);
}

// App pages only. /api stays out, so 8 MB uploads are not buffered by the proxy.
export const config = {
  matcher: ["/dashboard/:path*", "/new/:path*", "/imports/:path*", "/resumes/:path*", "/tailorings/:path*", "/applications/:path*", "/settings/:path*"],
};
