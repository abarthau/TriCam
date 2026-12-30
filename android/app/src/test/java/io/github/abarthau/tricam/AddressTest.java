package io.github.abarthau.tricam;

import static org.junit.Assert.*;

import org.junit.Test;

public class AddressTest {
    @Test
    public void completesTheAddress() {
        assertEquals("http://192.168.1.10:8097/", Address.normalise(" 192.168.1.10:8097 "));
        assertEquals("https://cam.example.org/tricam/", Address.normalise("HTTPS://Cam.example.org/tricam"));
        assertEquals("http://nas:8097/", Address.normalise("nas:8097/index.html?x=1#y"));
        assertEquals("http://nas/", Address.normalise("http://admin:secret@nas"));
        for (String bad : new String[] {null, "", "ftp://nas", "http://", "a b", "nas:99999", "javascript://x/%0aalert(1)", "file:///etc"}) assertNull(bad, Address.normalise(bad));
    }

    @Test
    public void recognisesTheServer() {
        assertTrue(Address.sameServer("http://nas/", "http://NAS:80/api/video/3"));
        for (String other : new String[] {"https://nas/", "http://nas:8080/", "http://nas.example.org/", "http://nas@autre.org/", "mailto:a@b", "blob:http://nas/x", "about:blank"})
            assertFalse(other, Address.sameServer("http://nas/", other));
    }

    @Test
    public void knowsPrivateNetworks() {
        for (String url : new String[] {"http://192.168.1.2/", "http://10.0.0.1/", "http://172.20.1.1/", "http://100.100.1.1/", "http://nas/", "http://nas.local/", "http://[fd00::1]/"}) assertTrue(url, Address.isLocal(url));
        for (String url : new String[] {"http://82.64.1.2/", "http://172.32.0.1/", "http://cam.example.org/", "http://[2a01::1]/"}) assertFalse(url, Address.isLocal(url));
    }

    @Test
    public void cleansFileNames() {
        assertEquals("a-b.jpg", Address.fileName("a/b.jpg"));
        assertEquals("-x.jpg", Address.fileName("../x.jpg"));
        assertEquals("tricam.jpg", Address.fileName(null));
    }
}
