// Bounded P-code execution of one original function or instruction window.
// Headless must pass -noanalysis -readOnly. The result is an
// emulated-original observation: it is not a native execution or live evidence.
//@category EU4.RE
import com.google.gson.*;
import ghidra.app.emulator.EmulatorHelper;
import ghidra.app.emulator.MemoryAccessFilter;
import ghidra.app.script.GhidraScript;
import ghidra.framework.Application;
import ghidra.program.model.address.Address;
import ghidra.program.model.address.AddressSpace;
import ghidra.program.model.mem.MemoryBlock;
import java.math.BigInteger;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;

public class EmulateFunction extends GhidraScript {

    private static final Set<String> REGISTERS = Set.of(
            "RAX", "RBX", "RCX", "RDX", "RSI", "RDI", "RBP",
            "R8", "R9", "R10", "R11", "R12", "R13", "R14", "R15");
    private static final int MAX_REGION = 0x10000;
    private static final int MAX_REGIONS = 16;
    private static final int MAX_STEPS_LIMIT = 4096;
    private static final long STACK_RESERVE = 0x2000;
    private long imageBase;

    private static final class Region {
        final Address address;
        final int size;
        final byte[] bytes;
        final String access;
        byte[] pre;
        byte[] post;

        Region(Address address, byte[] bytes, String access) {
            this.address = address;
            this.size = bytes.length;
            this.bytes = bytes;
            this.access = access;
        }
    }

    private static final class AccessLog extends MemoryAccessFilter {
        final String spaceName;
        final List<long[]> code;
        final List<long[]> stack;
        final List<Region> regions;
        boolean armed;
        long reads, writes, codeReads, codeWrites, stackReads, stackWrites,
                declaredReads, declaredWrites, undeclaredReads, undeclaredWrites,
                executableWrites;
        final List<String[]> violations = new ArrayList<>();

        AccessLog(String spaceName, List<long[]> code, List<long[]> stack,
                  List<Region> regions) {
            this.spaceName = spaceName;
            this.code = code;
            this.stack = stack;
            this.regions = regions;
        }

        @Override
        protected void processRead(AddressSpace space, long offset, int size, byte[] bytes) {
            record("read", space, offset, size);
        }

        @Override
        protected void processWrite(AddressSpace space, long offset, int size, byte[] bytes) {
            record("write", space, offset, size);
        }

        private void record(String kind, AddressSpace space, long offset, int size) {
            if (!armed || space == null || !spaceName.equals(space.getName())) return;
            boolean write = "write".equals(kind);
            if (write) writes++; else reads++;
            if (coveredBy(code, offset, size)) {
                if (write) {
                    executableWrites++;
                    addViolation(kind, "executable_write", offset, size);
                } else {
                    codeReads++;
                }
                return;
            }
            if (coveredBy(stack, offset, size)) {
                if (write) stackWrites++; else stackReads++;
                return;
            }
            Region matched = null;
            for (Region region : regions) {
                if (offset >= region.address.getOffset()
                        && offset + size <= region.address.getOffset() + region.size) {
                    matched = region;
                    break;
                }
            }
            boolean allowed = matched != null && (write
                    ? "read_write".equals(matched.access) || "write".equals(matched.access)
                    : "read_write".equals(matched.access) || "read".equals(matched.access));
            if (allowed) {
                if (write) declaredWrites++; else declaredReads++;
                return;
            }
            if (write) undeclaredWrites++; else undeclaredReads++;
            addViolation(kind, "undeclared", offset, size);
        }

        private void addViolation(String kind, String classification, long offset, int size) {
            if (violations.size() < 16) {
                violations.add(new String[] {kind, classification,
                        Long.toString(offset), Integer.toString(size)});
            }
        }

        long undeclared() {
            return undeclaredReads + undeclaredWrites;
        }
    }

    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        if (args.length < 2) {
            throw new IllegalArgumentException(
                    "usage: EmulateFunction.java <request.json> <response.json>");
        }
        JsonObject request = JsonParser.parseString(
                Files.readString(Path.of(args[0]))).getAsJsonObject();
        imageBase = currentProgram.getImageBase().getOffset();
        JsonObject out = identity();
        try {
            JsonObject result = emulate(request);
            out.addProperty("status", result.get("status").getAsString());
            out.add("result", result);
        } catch (IllegalArgumentException exception) {
            out.addProperty("status", "invalid_request");
            out.addProperty("detail", exception.getMessage());
        } catch (Exception exception) {
            out.addProperty("status", "unavailable");
            out.addProperty("detail", exception.toString());
        }
        Files.writeString(Path.of(args[1]), out.toString(), StandardCharsets.UTF_8);
    }

    private JsonObject identity() {
        return obj("program_name", currentProgram.getName(),
                "image_base", imageBase,
                "executable_sha256", currentProgram.getExecutableSHA256(),
                "ghidra_version", Application.getApplicationVersion());
    }

    private JsonObject emulate(JsonObject request) throws Exception {
        long entryRva = rva(request, "entry_rva");
        long endRva = rva(request, "end_rva");
        if (endRva <= entryRva || endRva - entryRva > 0x10000) {
            throw new IllegalArgumentException("end_rva must follow entry_rva in one bounded window");
        }
        int maxSteps = integer(request, "max_steps", 1, MAX_STEPS_LIMIT);
        Address entry = toAddr(imageBase + entryRva);
        Address end = toAddr(imageBase + endRva);
        if (!executable(entry) || !executable(end)) {
            throw new IllegalArgumentException("the declared window is not executable");
        }
        String scope = request.has("scope")
                ? request.get("scope").getAsString() : "instruction_window";
        if (!Set.of("instruction_window", "function_invocation").contains(scope)) {
            throw new IllegalArgumentException(
                    "scope must be instruction_window or function_invocation");
        }
        long sentinel = 0;
        if ("function_invocation".equals(scope)) {
            long returnRva = rva(request, "return_rva");
            Address returned = toAddr(imageBase + returnRva);
            if (!executable(returned)
                    || (returned.getOffset() >= entry.getOffset()
                        && returned.getOffset() < end.getOffset())) {
                throw new IllegalArgumentException(
                        "return_rva must be executable and outside the instruction window");
            }
            sentinel = returned.getOffset();
        }
        List<Region> regions = regions(request);
        MemoryBlock block = selectBlock(regions, entry, end);
        AddressSpace dataSpace = block.getStart().getAddressSpace();
        long highest = Math.max(block.getStart().getOffset() + 0x1000, entry.getOffset());
        for (Region region : regions) {
            highest = Math.max(highest, region.address.getOffset() + region.size);
        }
        long stackBase = align(highest, 16);
        long stackTop = stackBase + STACK_RESERVE;
        if (stackTop > block.getEnd().getOffset() + 1) {
            throw new IllegalArgumentException("the writable block cannot hold the experiment stack");
        }
        for (Region region : regions) {
            long regionEnd = region.address.getOffset() + region.size;
            if (regionEnd > stackBase && region.address.getOffset() < stackTop) {
                throw new IllegalArgumentException("a declared region overlaps the experiment stack");
            }
            if (regionEnd > entry.getOffset() && region.address.getOffset() < end.getOffset()) {
                throw new IllegalArgumentException("a declared region overlaps the instruction window");
            }
        }
        Address stack = toAddr(stackBase);
        Address rsp = toAddr(stackTop - 8);
        long entryRsp = rsp.getOffset();
        int stackSize = (int) (stackTop - stackBase);
        Map<String, BigInteger> requested = registers(request);
        List<long[]> code = new ArrayList<>();
        for (MemoryBlock executableBlock : currentProgram.getMemory().getBlocks()) {
            if (executableBlock.isExecute()) {
                code.add(new long[] {executableBlock.getStart().getOffset(),
                                     executableBlock.getEnd().getOffset() + 1});
            }
        }
        List<long[]> stackRange = List.of(new long[] {stackBase, stackTop});
        AccessLog log = new AccessLog(dataSpace.getName(), code, stackRange, regions);
        EmulatorHelper emulator = new EmulatorHelper(currentProgram);
        String termination;
        int executed = 0;
        String detail = null;
        JsonObject initialRegisters;
        JsonObject finalRegisters;
        byte[] stackPre;
        byte[] stackPost;
        long exitRsp;
        try {
            for (Region region : regions) {
                emulator.writeMemory(region.address, region.bytes);
            }
            byte[] stackBytes = new byte[stackSize];
            Arrays.fill(stackBytes, (byte) 0xCC);
            emulator.writeMemory(stack, stackBytes);
            /* The engine sentinel distinguishes a normal return inside the
               window from sequential window completion. A function-invocation
               experiment carries the declared caller return address instead. */
            emulator.writeMemoryValue(rsp, 8, sentinel);
            for (String name : REGISTERS) {
                emulator.writeRegister(name, BigInteger.ZERO);
            }
            emulator.writeRegister("RSP", rsp.getOffset());
            for (Map.Entry<String, BigInteger> item : requested.entrySet()) {
                emulator.writeRegister(item.getKey(), item.getValue());
            }
            emulator.writeRegister(emulator.getPCRegister(), entry.getOffset());
            for (Region region : regions) {
                region.pre = emulator.readMemory(region.address, region.size);
            }
            stackPre = emulator.readMemory(stack, stackSize);
            emulator.getEmulator().addMemoryAccessFilter(log);
            initialRegisters = registerSnapshot(emulator);
            log.armed = true;
            while (true) {
                Address pc = emulator.getExecutionAddress();
                if (pc.equals(end)) {
                    termination = "boundary";
                    break;
                }
                if (pc.getOffset() == sentinel && !pc.equals(entry)) {
                    termination = "return";
                    break;
                }
                if (pc.getOffset() < entry.getOffset() || pc.getOffset() >= end.getOffset()) {
                    termination = "unsupported_control_flow";
                    detail = "control flow left the declared window at " + pc;
                    break;
                }
                if (executed >= maxSteps) {
                    termination = "step_limit";
                    break;
                }
                if (!emulator.step(monitor)) {
                    termination = "memory_fault";
                    detail = emulator.getLastError();
                    break;
                }
                executed++;
            }
            log.armed = false;
            finalRegisters = registerSnapshot(emulator);
            for (Region region : regions) {
                region.post = emulator.readMemory(region.address, region.size);
            }
            stackPost = emulator.readMemory(stack, stackSize);
            try {
                BigInteger value = emulator.readRegister("RSP");
                exitRsp = value == null ? -1 : value.longValue();
            } catch (Exception exception) {
                exitRsp = -1;
            }
        } finally {
            emulator.dispose();
        }
        String status;
        if ("function_invocation".equals(scope)) {
            if ("return".equals(termination) && exitRsp == entryRsp + 8) {
                status = "completed";
            } else {
                status = "unsupported";
                detail = "the function did not complete a normal return with the declared stack";
            }
        } else {
            status = ("boundary".equals(termination) || "return".equals(termination))
                    ? "completed" : status(termination);
        }
        if (log.executableWrites > 0) {
            status = "unsupported";
            detail = "the function wrote executable memory";
        } else if (log.undeclared() > 0 && "completed".equals(status)) {
            status = "unsupported";
            detail = "the function accessed memory outside the declared experimental regions";
        }
        JsonObject result = obj("scope", scope, "entry_rva", hex(entryRva),
                "end_rva", hex(endRva), "max_steps", maxSteps,
                "executed_instructions", executed, "termination", termination,
                "completion", "function_invocation".equals(scope)
                        ? ("completed".equals(status) ? "function_invocation" : "incomplete")
                        : "instruction_window",
                "normal_return", "return".equals(termination),
                "return_pc", "return".equals(termination) ? hex(sentinel) : null,
                "entry_rsp", hex(entryRsp),
                "exit_rsp", exitRsp >= 0 ? hex(exitRsp) : null,
                "status", status, "tool",
                obj("name", "ghidra-pcode-emulator",
                    "version", Application.getApplicationVersion()));
        JsonObject writableBlock = new JsonObject();
        writableBlock.addProperty("name", block.getName());
        writableBlock.addProperty("address", hex(block.getStart().getOffset()));
        writableBlock.addProperty("size", block.getSize());
        result.add("writable_block", writableBlock);
        JsonArray regionResults = new JsonArray();
        for (Region region : regions) {
            JsonObject item = new JsonObject();
            item.addProperty("address", hex(region.address.getOffset()));
            item.addProperty("size", region.size);
            item.addProperty("access", region.access);
            item.addProperty("pre", hex(region.pre));
            item.addProperty("post", hex(region.post));
            regionResults.add(item);
        }
        result.add("regions", regionResults);
        JsonObject stackResult = new JsonObject();
        stackResult.addProperty("address", hex(stackBase));
        stackResult.addProperty("size", stackSize);
        stackResult.addProperty("access", "read_write");
        stackResult.addProperty("pre", hex(stackPre));
        stackResult.addProperty("post", hex(stackPost));
        result.add("stack", stackResult);
        JsonObject accessSummary = new JsonObject();
        accessSummary.addProperty("reads", log.reads);
        accessSummary.addProperty("writes", log.writes);
        accessSummary.addProperty("code_reads", log.codeReads);
        accessSummary.addProperty("code_writes", log.codeWrites);
        accessSummary.addProperty("stack_reads", log.stackReads);
        accessSummary.addProperty("stack_writes", log.stackWrites);
        accessSummary.addProperty("declared_reads", log.declaredReads);
        accessSummary.addProperty("declared_writes", log.declaredWrites);
        accessSummary.addProperty("undeclared", log.undeclared());
        accessSummary.addProperty("undeclared_reads", log.undeclaredReads);
        accessSummary.addProperty("undeclared_writes", log.undeclaredWrites);
        accessSummary.addProperty("executable_writes", log.executableWrites);
        result.add("access", accessSummary);
        JsonArray undeclared = new JsonArray();
        JsonArray violations = new JsonArray();
        int executableSampled = 0;
        for (String[] record : log.violations) {
            JsonObject item = new JsonObject();
            item.addProperty("kind", record[0]);
            item.addProperty("classification", record[1]);
            item.addProperty("address", hex(Long.parseLong(record[2])));
            item.addProperty("size", Integer.parseInt(record[3]));
            violations.add(item);
            if ("undeclared".equals(record[1])) {
                undeclared.add(item);
            } else if ("executable_write".equals(record[1])) {
                executableSampled++;
            }
        }
        result.add("undeclared", undeclared);
        result.add("violations", violations);
        result.addProperty("undeclared_truncated",
                           log.undeclared() > undeclared.size());
        result.addProperty("executable_write_truncated",
                           log.executableWrites > executableSampled);
        if (detail != null) result.addProperty("detail", detail);
        result.add("initial_registers", initialRegisters);
        result.add("registers", finalRegisters);
        result.add("supported", obj("registers",
                new TreeSet<>(REGISTERS), "engine_registers", List.of("RSP", "RIP"),
                "excluded_state", List.of("RFLAGS", "XMM")));
        JsonArray unsupported = new JsonArray();
        if (!"completed".equals(status)) unsupported.add(detail == null ? termination : detail);
        if (log.undeclared() > 0) unsupported.add("undeclared memory access");
        if (log.executableWrites > 0) unsupported.add("write to executable memory");
        result.add("unsupported", unsupported);
        return result;
    }

    private static boolean coveredBy(List<long[]> ranges, long offset, int size) {
        for (long[] range : ranges) {
            if (offset >= range[0] && offset + size <= range[1]) return true;
        }
        return false;
    }

    private List<Region> regions(JsonObject request) {
        JsonArray records = request.has("regions")
                ? request.getAsJsonArray("regions") : new JsonArray();
        if (records.size() > MAX_REGIONS) {
            throw new IllegalArgumentException("too many declared regions");
        }
        List<Region> regions = new ArrayList<>();
        for (JsonElement element : records) {
            JsonObject record = element.getAsJsonObject();
            String text = record.has("address") ? record.get("address").getAsString().trim() : "";
            if (!text.matches("0[xX][0-9a-fA-F]{1,16}")) {
                throw new IllegalArgumentException("a declared region has an invalid address");
            }
            long value = Long.parseUnsignedLong(text.substring(2), 16);
            if (value < 0 || value > 0x7FFF_FFFF_FFFF_FFFFL) {
                throw new IllegalArgumentException("a declared region address is out of range");
            }
            Address address = toAddr(value);
            boolean hasBytes = record.has("bytes");
            boolean hasSize = record.has("size");
            if (hasBytes == hasSize) {
                throw new IllegalArgumentException(
                        "a declared region must provide exactly one of bytes or size");
            }
            byte[] bytes;
            if (hasBytes) {
                String hex = record.get("bytes").getAsString().trim();
                if (!hex.matches("([0-9a-fA-F]{2})+") || hex.length() / 2 > MAX_REGION) {
                    throw new IllegalArgumentException("a declared region payload is invalid");
                }
                bytes = new byte[hex.length() / 2];
                for (int index = 0; index < bytes.length; index++) {
                    bytes[index] = (byte) Integer.parseInt(
                            hex.substring(index * 2, index * 2 + 2), 16);
                }
            } else {
                int size = integer(record, "size", 1, MAX_REGION);
                int fill = record.has("fill") ? integer(record, "fill", 0, 255) : 0;
                bytes = new byte[size];
                Arrays.fill(bytes, (byte) fill);
            }
            String access = record.has("access") ? record.get("access").getAsString() : "";
            if (!Set.of("read", "read_write", "write").contains(access)) {
                throw new IllegalArgumentException("a declared region has an invalid access mode");
            }
            MemoryBlock block = currentProgram.getMemory().getBlock(address);
            if (block == null || !block.isWrite()
                    || address.getOffset() + bytes.length > block.getEnd().getOffset() + 1) {
                throw new IllegalArgumentException(
                        "a declared region is not inside one writable memory block");
            }
            regions.add(new Region(address, bytes, access));
        }
        regions.sort(Comparator.comparingLong(item -> item.address.getOffset()));
        for (int index = 1; index < regions.size(); index++) {
            Region previous = regions.get(index - 1);
            if (previous.address.getOffset() + previous.size > regions.get(index).address.getOffset()) {
                throw new IllegalArgumentException("declared regions overlap");
            }
        }
        return regions;
    }

    private MemoryBlock selectBlock(List<Region> regions, Address entry, Address end) {
        if (!regions.isEmpty()) {
            MemoryBlock block = currentProgram.getMemory().getBlock(regions.get(0).address);
            for (Region region : regions) {
                if (currentProgram.getMemory().getBlock(region.address) != block) {
                    throw new IllegalArgumentException(
                            "all declared regions must be in one writable memory block");
                }
            }
            return block;
        }
        MemoryBlock selected = null;
        for (MemoryBlock block : currentProgram.getMemory().getBlocks()) {
            if (!block.isWrite() || block.getSize() < STACK_RESERVE + 0x1000) continue;
            if (selected == null || block.getSize() > selected.getSize()) selected = block;
        }
        if (selected == null) {
            throw new IllegalArgumentException("no writable memory block can hold the experiment");
        }
        return selected;
    }

    private JsonObject registerSnapshot(EmulatorHelper emulator) {
        JsonObject registers = new JsonObject();
        for (String name : REGISTERS) {
            registers.addProperty(name, hexValue(emulator, name));
        }
        registers.addProperty("RDI", hexValue(emulator, "RDI"));
        registers.addProperty("RSP", hexValue(emulator, "RSP"));
        registers.addProperty("RIP", hexValue(emulator, "RIP"));
        return registers;
    }

    private static String status(String termination) {
        return switch (termination) {
            case "boundary" -> "completed";
            case "step_limit" -> "step_limit";
            case "unsupported_control_flow" -> "unsupported";
            default -> "execution_error";
        };
    }

    private String hexValue(EmulatorHelper emulator, String name) {
        try {
            BigInteger value = emulator.readRegister(name);
            return value == null ? null : "0x" + value.toString(16);
        } catch (Exception exception) {
            return null;
        }
    }

    private Map<String, BigInteger> registers(JsonObject request) {
        Map<String, BigInteger> values = new LinkedHashMap<>();
        if (!request.has("registers")) return values;
        JsonObject records = request.getAsJsonObject("registers");
        for (Map.Entry<String, JsonElement> item : records.entrySet()) {
            String name = item.getKey();
            if (!REGISTERS.contains(name)) {
                throw new IllegalArgumentException("unsupported initial register " + name);
            }
            values.put(name, number(item.getValue()));
        }
        return values;
    }

    private BigInteger number(JsonElement value) {
        if (value.isJsonPrimitive() && value.getAsJsonPrimitive().isString()) {
            String text = value.getAsString();
            if (!text.matches("0[xX][0-9a-fA-F]{1,16}|[0-9]{1,20}")) {
                throw new IllegalArgumentException("invalid register value " + text);
            }
            return new BigInteger(text.startsWith("0x") || text.startsWith("0X")
                    ? text.substring(2) : text, text.startsWith("0x") || text.startsWith("0X") ? 16 : 10);
        }
        if (value.isJsonPrimitive() && value.getAsJsonPrimitive().isNumber()) {
            return BigInteger.valueOf(value.getAsLong());
        }
        throw new IllegalArgumentException("invalid register value");
    }

    private boolean executable(Address address) {
        MemoryBlock block = currentProgram.getMemory().getBlock(address);
        return block != null && block.isExecute();
    }

    private static long rva(JsonObject request, String key) {
        if (!request.has(key)) throw new IllegalArgumentException("missing " + key);
        String text = request.get(key).getAsString().trim();
        if (!text.matches("0[xX][0-9a-fA-F]{1,12}")) {
            throw new IllegalArgumentException("invalid " + key);
        }
        return Long.parseLong(text.substring(2), 16);
    }

    private static int integer(JsonObject request, String key, int low, int high) {
        if (!request.has(key)) throw new IllegalArgumentException("missing " + key);
        int value = request.get(key).getAsInt();
        if (value < low || value > high) {
            throw new IllegalArgumentException(key + " is outside " + low + ".." + high);
        }
        return value;
    }

    private static long align(long value, long alignment) {
        return (value + alignment - 1) / alignment * alignment;
    }

    private static String hex(long value) {
        return "0x" + Long.toHexString(value);
    }

    private static String hex(byte[] bytes) {
        StringBuilder text = new StringBuilder(bytes.length * 2);
        for (byte value : bytes) {
            text.append(String.format("%02x", value & 0xFF));
        }
        return text.toString();
    }

    private static JsonObject obj(Object... pairs) {
        JsonObject object = new JsonObject();
        for (int index = 0; index < pairs.length; index += 2) {
            object.add(String.valueOf(pairs[index]), JsonParser.parseString(
                    new Gson().toJson(pairs[index + 1])));
        }
        return object;
    }
}
