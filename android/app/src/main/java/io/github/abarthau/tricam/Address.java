package io.github.abarthau.tricam;

import java.net.URI;
import java.net.URISyntaxException;
import java.util.Locale;

/** Adresse du serveur, sans rien d'Android pour pouvoir l'essayer seule. */
final class Address {
    private Address() {}

    /** « 192.168.1.10:8097 » devient « http://192.168.1.10:8097/ ». Renvoie null si l'adresse est incorrecte. */
    static String normalise(String typed) {
        String text = typed == null ? "" : typed.trim();
        if (!text.contains("://")) text = "http://" + text;
        try {
            URI uri = new URI(text);
            String scheme = uri.getScheme().toLowerCase(Locale.ROOT), host = uri.getHost();
            if (host == null || !scheme.equals("http") && !scheme.equals("https") || uri.getPort() > 65535 || uri.getPort() == 0) return null;
            String path = uri.getPath() == null ? "" : uri.getPath();
            if (path.endsWith("/index.html")) path = path.substring(0, path.length() - 10);
            if (!path.endsWith("/")) path += "/";
            return new URI(scheme, null, host.toLowerCase(Locale.ROOT), uri.getPort(), path, null, null).toASCIIString();
        } catch (URISyntaxException e) {
            return null;
        }
    }

    static int port(URI uri) {
        return uri.getPort() > 0 ? uri.getPort() : "https".equalsIgnoreCase(uri.getScheme()) ? 443 : 80;
    }

    /** Même protocole, même machine et même port. */
    static boolean sameServer(String a, String b) {
        try {
            URI x = new URI(a), y = new URI(b);
            return x.getHost() != null && x.getHost().equalsIgnoreCase(y.getHost()) && x.getScheme().equalsIgnoreCase(y.getScheme()) && port(x) == port(y);
        } catch (URISyntaxException | NullPointerException e) {
            return false;
        }
    }

    /** Adresse d'un réseau privé ou d'un VPN : le HTTP y est habituel. */
    static boolean isLocal(String url) {
        String host = URI.create(url).getHost();
        if (host.startsWith("[")) return host.equals("[::1]") || host.matches("\\[f[cde].*");
        if (host.matches("\\d+\\.\\d+\\.\\d+\\.\\d+")) {
            String[] p = host.split("\\.");
            int a = Integer.parseInt(p[0]), b = Integer.parseInt(p[1]);
            return a == 10 || a == 127 || a == 192 && b == 168 || a == 172 && b >= 16 && b < 32 || a == 169 && b == 254 || a == 100 && b >= 64 && b < 128;
        }
        return !host.contains(".") || host.matches(".*\\.(local|lan|home|internal|localdomain|home\\.arpa)");
    }

    /** Nom de fichier sans chemin ni caractère interdit. */
    static String fileName(String wanted) {
        String name = wanted == null ? "" : wanted.replaceAll("[\\\\/:*?\"<>|\\p{Cntrl}]", "-").replaceAll("^\\.+", "");
        if (name.length() > 120) name = name.substring(name.length() - 120);
        return name.isEmpty() ? "tricam.jpg" : name;
    }
}
