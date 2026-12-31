package io.github.abarthau.tricam;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;
import java.io.File;
import java.io.FileNotFoundException;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;

/** Prête une image aux applications choisies dans le menu de partage, le temps du partage. */
public final class SharedImages extends ContentProvider {
    static Uri put(Context c, String name, byte[] data) throws IOException {
        File folder = folder(c);
        Path root = folder.toPath().normalize(), file = root.resolve(Address.fileName(name)).normalize();
        if (!file.startsWith(root)) throw new IOException("nom refusé");
        File[] old = folder.listFiles();
        if (old != null) for (File f : old) if (System.currentTimeMillis() - f.lastModified() > 3_600_000L) Files.deleteIfExists(f.toPath());
        Files.write(file, data);
        return new Uri.Builder().scheme("content").authority("io.github.abarthau.tricam.partage").appendPath(file.getFileName().toString()).build();
    }

    private static File folder(Context c) throws IOException {
        File folder = new File(c.getCacheDir(), "partage");
        Files.createDirectories(folder.toPath());
        return folder;
    }

    private File file(Uri uri) throws FileNotFoundException {
        String name = uri.getLastPathSegment();
        try {
            // Le nom est nettoyé à l'écriture : tout autre nom est refusé, « ../ » compris.
            File file = name == null || !name.equals(Address.fileName(name)) ? null : new File(folder(getContext()), name);
            if (file != null && file.isFile()) return file;
        } catch (IOException e) {
            // même réponse que pour un fichier absent
        }
        throw new FileNotFoundException(String.valueOf(name));
    }

    @Override
    public boolean onCreate() {
        return true;
    }

    @Override
    public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
        if (!"r".equals(mode)) throw new FileNotFoundException(mode);
        return ParcelFileDescriptor.open(file(uri), ParcelFileDescriptor.MODE_READ_ONLY);
    }

    @Override
    public String getType(Uri uri) {
        return String.valueOf(uri.getLastPathSegment()).endsWith(".png") ? "image/png" : "image/jpeg";
    }

    @Override
    public Cursor query(Uri uri, String[] wanted, String where, String[] args, String order) {
        String[] columns = {OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE};
        MatrixCursor rows = new MatrixCursor(columns, 1);
        try {
            File file = file(uri);
            rows.addRow(new Object[] {file.getName(), file.length()});
        } catch (FileNotFoundException e) {
            // aucune ligne
        }
        return rows;
    }

    @Override
    public Uri insert(Uri uri, ContentValues values) {
        throw new UnsupportedOperationException();
    }

    @Override
    public int delete(Uri uri, String where, String[] args) {
        throw new UnsupportedOperationException();
    }

    @Override
    public int update(Uri uri, ContentValues values, String where, String[] args) {
        throw new UnsupportedOperationException();
    }
}
